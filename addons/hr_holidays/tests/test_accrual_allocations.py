import datetime
import copy
import inspect
from datetime import date

from freezegun import freeze_time
from psycopg2 import IntegrityError

from odoo import Command
from odoo.tests import tagged, Form
from odoo.exceptions import UserError, ValidationError
from odoo.tools import mute_logger
from odoo.tools.date_utils import parse_iso_date

from odoo.addons.hr_holidays.tests.common import TestHrHolidaysCommon


class AccrualPlanDuplicataError(Exception):
    """ Happens when there are 2 "identical" accrual plans """


class ArgumentsError(Exception):
    """ Happens when the arguments of the function are invalid """


@tagged('post_install', '-at_install', 'accruals')
class TestAccrualAllocations(TestHrHolidaysCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.department = cls.env['hr.department'].create({
            'name': 'Test Department',
        })

        accrual_plan_by_signature = {}
        work_entry_type_by_signature = {}
        pending_accrual_plans = []

        def _queue_accrual_plan(attr_name, vals_list):
            """ Queue an accrual plan for batched creation at the end of setUpClass. """
            vals = copy.deepcopy(vals_list)
            vals['name'] = f'Accrual plan line {inspect.currentframe().f_back.f_lineno}'
            pending_accrual_plans.append((attr_name, vals))

        def _create_work_entry_type(work_entry_type_by_signature, vals_list):
            vals_list['name'] = vals_list['code'] = f'Work entry type line {inspect.currentframe().f_back.f_lineno}'
            work_entry_type = cls.env['hr.work.entry.type'].create(vals_list)
            work_entry_type_signature = _get_work_entry_type_signature(work_entry_type)
            if work_entry_type_signature in work_entry_type_by_signature:
                raise AccrualPlanDuplicataError(
                    f'Work entry type duplicata detected with work entry type named:\n{work_entry_type_by_signature[work_entry_type_signature]}\nSignature:\n{work_entry_type_signature}')
            work_entry_type_by_signature[work_entry_type_signature] = work_entry_type.name
            return work_entry_type

        def _get_accrual_plan_signature(accrual_plan):
            """ Returns the signature of the plan

                This function only takes what are considered the "most important" parameters into account, because considering the number
                of option an accrual plan has, it would be too heavy to create one unit test per combination of parameters.

                If you still wish to create a new test case for an accrual plan that has the same hash, simply modify the fields at the beginning
                of the new test.
            """
            plan_signature = (f"{accrual_plan.transition_mode},{accrual_plan.is_based_on_worked_time},{accrual_plan.accrued_gain_time}"
                f",{'carryover' if accrual_plan.can_be_carryover else 'no_carryover'},{accrual_plan.carryover_date}")
            for level in accrual_plan.level_ids:
                plan_signature += (f",{level.start_count},{level.start_type},{level.frequency},{level.added_value_type},"
                    f"{level.action_with_unused_accruals},{level.carryover_options},{'expiring' if level.accrual_validity else 'not_expiring'},{'capped' if level.cap_accrued_time else 'uncapped'},{'capped_y' if level.cap_accrued_time_yearly else 'uncapped_y'},")
            return plan_signature[:-1]

        def _get_work_entry_type_signature(work_entry_type):
            return (f"{work_entry_type.count_as},{work_entry_type.requires_allocation},{work_entry_type.elligible_for_accrual_rate},{work_entry_type.request_unit},"
                f"{work_entry_type.unit_of_measure},{work_entry_type.allocation_validation_type},{work_entry_type.allows_negative}")

        cls.work_entry_type = _create_work_entry_type(work_entry_type_by_signature, {
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'hr',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        cls.work_entry_type_hour = _create_work_entry_type(work_entry_type_by_signature, {
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'hr',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })
        cls.work_entry_type_hour_day = _create_work_entry_type(work_entry_type_by_signature, {
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'hr',
            'request_unit': 'day',
            'unit_of_measure': 'hour',
        })
        cls.work_entry_type_day_hour = _create_work_entry_type(work_entry_type_by_signature, {
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'hr',
            'request_unit': 'hour',
            'unit_of_measure': 'day',
        })

        accrual_plan1_levels_fields = {
            'added_value_type': 'day',
            'frequency': 'monthly',
            'accrual_validity': True,
            'accrual_validity_count': 3,
            'accrual_validity_type': 'month',
            'action_with_unused_accruals': 'all',
        }
        accrual_plan1_levels = [
            Command.create({
                **accrual_plan1_levels_fields,
                'milestone_date': 'creation',
                'added_value': 1,
            }),
            Command.create({
                **accrual_plan1_levels_fields,
                'milestone_date': 'after',
                'start_count': 13,
                'start_type': 'month',
                'added_value': 2,
            }),
        ]
        cls.work_entry_type_day = _create_work_entry_type(work_entry_type_by_signature, {
            'count_as': 'absence',
            'requires_allocation': 'yes',
            'allocation_validation_type': 'no_validation',
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        _queue_accrual_plan('accrual_plan_start1', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'start',
            'carryover_date': 'allocation',
            'can_be_carryover': True,
            'level_ids': accrual_plan1_levels,
            'work_entry_type_id': cls.work_entry_type_day.id,
        })
        _queue_accrual_plan('accrual_plan_end1', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'end',
            'carryover_date': 'allocation',
            'can_be_carryover': True,
            'level_ids': accrual_plan1_levels,
            'work_entry_type_id': cls.work_entry_type_day.id,
        })
        _queue_accrual_plan('accrual_plan_monthly_end', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'end',
            'carryover_date': 'allocation',
            'can_be_carryover': True,
            'level_ids': [Command.create({
                'start_count': 0,
                'added_value_type': 'day',
                'added_value': 2,
                'frequency': 'monthly',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type_day.id,
        })

        accrual_plan2_levels_fields = {
            'added_value_type': 'day',
            'frequency': 'monthly',
            'accrual_validity': True,
            'accrual_validity_count': 3,
            'accrual_validity_type': 'month',
            'action_with_unused_accruals': 'all',
        }
        _queue_accrual_plan('accrual_plan2', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'end',
            'carryover_date': 'allocation',
            'can_be_carryover': True,
            'transition_mode': 'end_of_accrual',
            'level_ids': [
                Command.create({
                    **accrual_plan2_levels_fields,
                    'milestone_date': 'creation',
                    'added_value': 1,
                }),
                Command.create({
                    **accrual_plan2_levels_fields,
                    'milestone_date': 'after',
                    'start_count': 1,
                    'start_type': 'month',
                    'added_value': 2,
                }),
            ],
            'work_entry_type_id': cls.work_entry_type_day.id,
        })
        _queue_accrual_plan('accrual_plan_monthly_end_max_leaves', {
            'name': 'Accrual Plan For Test',
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'end',
            'carryover_date': 'allocation',
            'can_be_carryover': True,
            'level_ids': [Command.create({
                'start_count': 0,
                'added_value_type': 'day',
                'added_value': 2,
                'frequency': 'monthly',
                'action_with_unused_accruals': 'all',
                'cap_accrued_time': True,
                'maximum_leave': 10,
            })],
            'work_entry_type_id': cls.work_entry_type_day.id,
        })
        _queue_accrual_plan('accrual_plan_yearly_max_carriedover_days_start', {
            'name': '21 days per year, 5 carryover max',
            'transition_mode': 'immediately',
            'carryover_date': 'year_start',
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'level_ids': [
                Command.create({
                    'milestone_date': 'creation',
                    'added_value': 21,
                    'frequency': 'yearly',
                    "action_with_unused_accruals": "all",
                    "carryover_options": "limited",
                    "max_carriedover_duration": 5,
                }),
            ],
            'work_entry_type_id': cls.work_entry_type_day.id,
        })
        _queue_accrual_plan('accrual_plan_monthly_start_carryover_lost', {
            'name': '1 day per month start - carryover 1st of Mai',
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '5',
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'level_ids': [
                Command.create({
                    'milestone_date': 'creation',
                    "added_value": 1,
                    "frequency": "monthly",
                    "action_with_unused_accruals": "lost",
                }),
            ],
            'work_entry_type_id': cls.work_entry_type_hour_day.id,
        })
        first_accrual_plan_level = Command.create({
            'milestone_date': 'creation',
            'added_value_type': 'day',
            'added_value': 2,
            'frequency': 'monthly',
            'first_day': 15,
            'action_with_unused_accruals': 'all',
        })
        second_accrual_plan_level = Command.create({
            'milestone_date': 'after',
            'start_count': 12,
            'start_type': 'month',
            'added_value_type': 'day',
            'added_value': 3,
            'frequency': 'monthly',
            'first_day': 15,
            'action_with_unused_accruals': 'all',
        })
        _queue_accrual_plan('accrual_plan_monthly_start_carryover_year_start', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'level_ids': [first_accrual_plan_level],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_monthly_end_carryover_year_start', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'end',
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'level_ids': [first_accrual_plan_level],
            'work_entry_type_id': cls.work_entry_type_day.id,
        })

        _queue_accrual_plan('accrual_plan_monthly_end_carryover_year_start_2_lvls', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'end',
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'transition_mode': 'immediately',
            'level_ids': [first_accrual_plan_level, second_accrual_plan_level],
            'work_entry_type_id': cls.work_entry_type_day.id,
        })

        _queue_accrual_plan('accrual_plan_monthly_start_carryover_year_start_2_lvls', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'transition_mode': 'immediately',
            'level_ids': [first_accrual_plan_level, second_accrual_plan_level],
            'work_entry_type_id': cls.work_entry_type_day.id,
        })

        _queue_accrual_plan('accrual_plan_monthly_start_carryover_lost_hour', {
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '5',
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'level_ids': [
                Command.create({
                    'milestone_date': 'creation',
                    "added_value": 8,
                    'added_value_type': 'hour',
                    "frequency": "monthly",
                    "action_with_unused_accruals": "lost",
                }),
            ],
            'work_entry_type_id': cls.work_entry_type_day_hour.id,
        })

        _queue_accrual_plan('based_on_work_time_accrual_plan_daily', {
            'is_based_on_worked_time': True,
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'creation',
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'daily',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })

        _queue_accrual_plan('accrual_plan_daily_end_max_1_leave', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'daily',
                'cap_accrued_time': True,
                'maximum_leave': 1,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })

        _queue_accrual_plan('accrual_plan_daily_1_hour_4_max_leave', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'added_value_type': 'hour',
                'frequency': 'daily',
                'cap_accrued_time': True,
                'maximum_leave': 4,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })

        _queue_accrual_plan('weekly_accrual_plan', {
            'can_be_carryover': True,
            'carryover_date': 'allocation',
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 1,
                'frequency': 'daily',
                'cap_accrued_time': False,
                'action_with_unused_accruals': 'lost',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })

        _queue_accrual_plan('accrual_plan_monthly_end_carry_over_lost_year_start', {
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'accrued_gain_time': 'end',
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 1,
                'frequency': 'monthly',
                'first_day': '31',
                'cap_accrued_time': False,
                'action_with_unused_accruals': 'lost',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })

        cls.work_entry_type_no_negative = cls.env['hr.work.entry.type'].create({
            'name': 'Test Accrual - No negative',
            'code': 'Test Accrual - No negative',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'leave_validation_type': 'no_validation',
            'allows_negative': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        cls.work_entry_type_negative = cls.env['hr.work.entry.type'].create({
            'name': 'Test Accrual - Negative',
            'code': 'Test Accrual - Negative',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'leave_validation_type': 'no_validation',
            'allows_negative': True,
            'max_allowed_negative': 1,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })

        _queue_accrual_plan('accrual_plan_period_end_monthly_max_carryover_year_start_no_negative', {
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'accrued_gain_time': 'end',
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 1,
                'frequency': 'monthly',
                'first_day': '31',
                'action_with_unused_accruals': 'all',
                'carryover_options': 'limited',
                'max_carriedover_duration': 5,
            })],
            'work_entry_type_id': cls.work_entry_type_no_negative.id,
        })
        # skipping the signature check for this as the test is batch creating allocations with diff work entry type.
        cls.accrual_plan_period_end_monthly_max_carryover_year_start_negative = cls.env['hr.leave.accrual.plan'].create({
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'accrued_gain_time': 'end',
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 1,
                'frequency': 'monthly',
                'first_day': '31',
                'action_with_unused_accruals': 'all',
                'carryover_options': 'limited',
                'max_carriedover_duration': 5,
            })],
            'work_entry_type_id': cls.work_entry_type_negative.id,
        })
        _queue_accrual_plan('dummy_accrual_plan', {
            'can_be_carryover': True,
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_hourly_based_on_work', {
            'is_based_on_worked_time': True,
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'hourly',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_daily_end', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'end',
            'carryover_date': 'allocation',
            'level_ids': [Command.create({
                'milestone_date': 'creation',
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'daily',
                'action_with_unused_accruals': 'all',
                'cap_accrued_time': False,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_daily_end_after_1d', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'end',
            'carryover_date': 'allocation',
            'level_ids': [Command.create({
                'milestone_date': 'after',
                'start_count': 1,
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'daily',
                'action_with_unused_accruals': 'all',
                'cap_accrued_time': False,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_weekly', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'added_value_type': 'day',
                'start_type': 'day',
                'added_value': 1,
                'frequency': 'weekly',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_bimonthly', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'frequency': 'bimonthly',
                'first_day': 1,
                'second_day': 15,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_monthly', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'added_value_type': 'day',
                'start_type': 'day',
                'added_value': 1,
                'frequency': 'monthly',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_biyearly', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'frequency': 'biyearly',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_yearly', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'frequency': 'yearly',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_hourly', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'hourly',
                'action_with_unused_accruals': 'all',
                'cap_accrued_time': True,
                'maximum_leave': 10000,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_based_on_worked_time', {
            'is_based_on_worked_time': True,
            'can_be_carryover': True,
            'level_ids': [Command.create({
                'added_value_type': 'day',
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 5,
                'frequency': 'weekly',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_monthly_31th_max_carryover_duration', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'added_value_type': 'hour',
                'first_day': 31,
                'frequency': 'monthly',
                'action_with_unused_accruals': 'all',
                'carryover_options': 'limited',
                'max_carriedover_duration': 4,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_2_lvls_weekly', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'frequency': 'weekly',
                'cap_accrued_time': True,
                'maximum_leave': 1,
            }), (0, 0, {
                'milestone_date': 'after',
                'start_count': 10,
                'start_type': 'day',
                'added_value': 1,
                'frequency': 'weekly',
                'cap_accrued_time': True,
                'maximum_leave': 1,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_daily_carryover_lost', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'daily',
                'cap_accrued_time': True,
                'maximum_leave': 20,
                'action_with_unused_accruals': 'lost',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_yearly_carryover_limited_10', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'creation',
                'added_value': 2,
                'added_value_type': 'day',
                'frequency': 'yearly',
                'action_with_unused_accruals': 'all',
                'carryover_options': 'limited',
                'max_carriedover_duration': 10,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_daily_max_leave_carryover_limited', {
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'frequency': 'daily',
                'cap_accrued_time': True,
                'maximum_leave': 25,
                'action_with_unused_accruals': 'all',
                'carryover_options': 'limited',
                'max_carriedover_duration': 15,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_biyearly_2_levels', {
            'name': 'Accrual Plan For Test',
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 15,
                'frequency': 'biyearly',
                'action_with_unused_accruals': 'all',
            }), (0, 0, {
                'milestone_date': 'after',
                'start_count': 4,
                'start_type': 'month',
                'added_value': 10,
                'frequency': 'biyearly',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_3_levels_monthly_max_leaves', {
            'name': 'Accrual Plan For Test',
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'after',
                'start_count': 2,
                'start_type': 'month',
                'added_value': 3,
                'frequency': 'monthly',
                'cap_accrued_time': True,
                'maximum_leave': 3,
                'action_with_unused_accruals': 'all',
                'first_day': 31,
            }), (0, 0, {
                'milestone_date': 'after',
                'start_count': 3,
                'start_type': 'month',
                'added_value': 6,
                'frequency': 'monthly',
                'cap_accrued_time': True,
                'maximum_leave': 6,
                'action_with_unused_accruals': 'all',
                'first_day': 31,
            }), (0, 0, {
                'milestone_date': 'after',
                'start_count': 4,
                'start_type': 'month',
                'added_value': 1,
                'frequency': 'monthly',
                'action_with_unused_accruals': 'all',
                'first_day': 31,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_yearly_carryover_lost', {
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'level_ids': [
                (0, 0, {
                    'milestone_date': 'creation',
                    'added_value': 3,
                    'added_value_type': 'day',
                    'frequency': 'yearly',
                    'action_with_unused_accruals': 'lost',
                }),
            ],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_weekly_5_max_leave', {
            'name': 'Accrual Plan For Test',
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'creation',
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'weekly',
                'cap_accrued_time': True,
                'maximum_leave': 5,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_weekly_hour_max_leaves', {
            'name': 'Accrual Plan For Test',
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'creation',
                'added_value': 3,
                'added_value_type': 'hour',
                'frequency': 'weekly',
                'cap_accrued_time': True,
                'maximum_leave': 10,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type_hour.id,
        })
        _queue_accrual_plan('accrual_plan_daily_5_max_leaves', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 1,
                'frequency': 'daily',
                'cap_accrued_time': True,
                'maximum_leave': 5,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        cls.work_entry_type_absence_hour_hour = _create_work_entry_type(work_entry_type_by_signature, {
            'name': 'Test Leave Type 2',
            'code': 'Test Leave Type 2',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'request_unit': 'hour',
            'unit_of_measure': 'hour',
        })
        _queue_accrual_plan('accrual_plan_hourly_max_leaves_capped_yearly', {
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'creation',
                'added_value': 1,
                'added_value_type': 'hour',
                'frequency': 'hourly',
                'cap_accrued_time': True,
                'maximum_leave': 24,
                'cap_accrued_time_yearly': True,
                'maximum_leave_yearly': 16,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type_absence_hour_hour.id,
        })
        _queue_accrual_plan('accrual_plan_monthly_start_15_max_leaves', {
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'creation',
                'added_value': 1.5,
                'added_value_type': 'day',
                'frequency': 'monthly',
                'first_day': 13,
                'cap_accrued_time': True,
                'maximum_leave': 4,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })

        _queue_accrual_plan('accrual_plan_2_lvls_start_weekly_max_leaves', {
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'level_ids': [
                (0, 0, {
                    'added_value_type': 'day',
                    'milestone_date': 'creation',
                    'added_value': 1,
                    'frequency': 'weekly',
                    'week_day': '2',
                    'cap_accrued_time': True,
                    'maximum_leave': 8,
                }),
                (0, 0, {
                    'milestone_date': 'after',
                    'start_count': 3,
                    'start_type': 'month',
                    'added_value': 2,
                    'frequency': 'weekly',
                    'week_day': '2',
                    'cap_accrued_time': True,
                    'maximum_leave': 5,
                }),
            ],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        cls.work_entry_type_absence_half_day_day = _create_work_entry_type(work_entry_type_by_signature, {
            'name': 'Paid Time Off 2',
            'code': 'Paid Time Off 2',
            'requires_allocation': False,
            'count_as': 'absence',
            'request_unit': 'half_day',
            'unit_of_measure': 'day',
        })
        cls.work_entry_type_accrual_non_elligible_absence_day_day = _create_work_entry_type(work_entry_type_by_signature, {
            'name': 'Paid Time Off 2',
            'code': 'Paid Time Off 2',
            'count_as': 'absence',
            'requires_allocation': False,
            'elligible_for_accrual_rate': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        cls.work_entry_type_accrual_elligible_absence_day_day = _create_work_entry_type(work_entry_type_by_signature, {
            'name': 'Paid Time Off 2',
            'code': 'Paid Time Off 2',
            'count_as': 'absence',
            'requires_allocation': False,
            'elligible_for_accrual_rate': True,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        cls.work_entry_type_working_time_day_day = _create_work_entry_type(work_entry_type_by_signature, {
            'name': 'Remote Work',
            'code': 'Remote Work',
            'count_as': 'working_time',
            'requires_allocation': False,
            'request_unit': 'day',
            'unit_of_measure': 'day',
        })
        _queue_accrual_plan('accrual_plan_monthly_start_max_69_carriedover', {
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'carryover_date': 'other',
            'carryover_day': 20,
            'carryover_month': '4',
            'level_ids': [(0, 0, {
                'milestone_date': 'creation',
                'added_value': 10,
                'added_value_type': 'day',
                'frequency': 'monthly',
                'first_day': 11,
                'action_with_unused_accruals': 'all',
                'carryover_options': 'limited',
                'max_carriedover_duration': 69,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_3_lvls_monthly_biyearly_yearly_carryover_policy_change', {
            'accrued_gain_time': 'end',
            'can_be_carryover': True,
            'carryover_date': 'other',
            'carryover_day': 5,
            'carryover_month': '6',
            'level_ids': [
                (0, 0, {
                    'added_value_type': 'day',
                    'milestone_date': 'after',
                    'start_count': 5,
                    'start_type': 'day',
                    'added_value': 1,
                    'frequency': 'monthly',
                    'first_day': 9,
                    'cap_accrued_time': True,
                    'maximum_leave': 15,
                    'action_with_unused_accruals': 'all',
                    'carryover_options': 'limited',
                    'max_carriedover_duration': 13,
                }),
                (0, 0, {
                    'milestone_date': 'after',
                    'start_count': 9,
                    'start_type': 'month',
                    'added_value': 2,
                    'frequency': 'biyearly',
                    'first_month_day': 17,
                    'first_month': '2',
                    'second_month_day': 29,
                    'second_month': '10',
                    'cap_accrued_time': True,
                    'maximum_leave': 10,
                    'action_with_unused_accruals': 'all',
                    'carryover_options': 'limited',
                    'max_carriedover_duration': 20,
                }),
                (0, 0, {
                    'milestone_date': 'after',
                    'start_count': 17,
                    'start_type': 'month',
                    'added_value': 12,
                    'frequency': 'yearly',
                    'yearly_month': '7',
                    'yearly_day': 15,
                    'cap_accrued_time': True,
                    'maximum_leave': 21,
                    'action_with_unused_accruals': 'lost',
                }),
            ],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_weekly_carryover_lost', {
            'can_be_carryover': True,
            'carryover_date': 'allocation',
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 1,
                'frequency': 'weekly',
                'cap_accrued_time': False,
                'action_with_unused_accruals': 'lost',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })

        _queue_accrual_plan('accrual_plan_monthly_hour', {
            'is_based_on_worked_time': False,
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'added_value_type': 'hour',
                'frequency': 'monthly',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type_absence_hour_hour.id,
        })
        _queue_accrual_plan('accrual_plan_monthly_start_carryover_allocation_lost', {
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'carryover_date': 'allocation',
            'level_ids': [(0, 0, {
                'milestone_date': 'creation',
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'monthly',
                'first_day': 27,
                'action_with_unused_accruals': 'lost',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_monthly_carryover_all', {
            'is_based_on_worked_time': False,
            'accrued_gain_time': 'end',
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 4,
                'added_value_type': 'hour',
                'frequency': 'monthly',
                'cap_accrued_time': True,
                'maximum_leave': 100,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_daily_start_max_leaves_carryover_year_start', {
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'daily',
                'cap_accrued_time': True,
                'maximum_leave': 10,
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type_day.id,
        })
        _queue_accrual_plan('accrual_plan_daily_carryover_year_start_all_work_time', {
            'is_based_on_worked_time': True,
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'accrued_gain_time': 'end',
            'level_ids': [
                (0, 0, {
                    'added_value_type': 'day',
                    'milestone_date': 'after',
                    'start_count': 1,
                    'start_type': 'day',
                    'added_value': 1,
                    'frequency': 'daily',
                    'action_with_unused_accruals': 'all',
                }),
            ],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_2_lvls_yearly_carryover_lost', {
            'can_be_carryover': True,
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '7',
            'level_ids': [(0, 0, {
                'added_value': 12,
                'added_value_type': 'day',
                'frequency': 'yearly',
                'milestone_date': 'creation',
                'action_with_unused_accruals': 'lost',
            }),
            (0, 0, {
                'added_value': 14,
                'added_value_type': 'day',
                'frequency': 'yearly',
                'milestone_date': 'after',
                'start_count': 18,
                'start_type': 'month',
                'action_with_unused_accruals': 'lost',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_2_lvls_monthly_carryover_lost_limited', {
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '6',
            'level_ids': [(0, 0, {
                'added_value': 1,
                'added_value_type': 'day',
                'frequency': 'monthly',
                'milestone_date': 'creation',
                'action_with_unused_accruals': 'lost',
            }),
            (0, 0, {
                'added_value': 2,
                'added_value_type': 'day',
                'frequency': 'monthly',
                'milestone_date': 'after',
                'start_count': 9,
                'start_type': 'month',
                'action_with_unused_accruals': 'all',
                'carryover_options': 'limited',
                'max_carriedover_duration': 5,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_2_lvls_start_yearly_carryover_lost_all', {
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '6',
            'level_ids': [(0, 0, {
                'added_value': 10,
                'added_value_type': 'day',
                'frequency': 'yearly',
                'milestone_date': 'creation',
                'action_with_unused_accruals': 'lost',
            }),
            (0, 0, {
                'added_value': 12,
                'added_value_type': 'day',
                'frequency': 'yearly',
                'milestone_date': 'after',
                'start_count': 32,
                'start_type': 'month',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_2_lvls_biyearly_expiring', {
            'can_be_carryover': True,
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '4',
            'level_ids': [(0, 0, {
                'milestone_date': 'creation',
                'added_value': 10,
                'added_value_type': 'day',
                'frequency': 'biyearly',
                'action_with_unused_accruals': 'all',
                'accrual_validity': True,
                'accrual_validity_type': 'month',
                'accrual_validity_count': 5,
            }),
            (0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'after',
                'start_count': 13,
                'start_type': 'month',
                'added_value': 15,
                'frequency': 'biyearly',
                'action_with_unused_accruals': 'all',
                'accrual_validity': True,
                'accrual_validity_type': 'month',
                'accrual_validity_count': 2,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_2_lvls_yearly_monthly_expiring', {
            'can_be_carryover': True,
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '5',
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 10,
                'frequency': 'yearly',
                'action_with_unused_accruals': 'all',
                'accrual_validity': True,
                'accrual_validity_type': 'month',
                'accrual_validity_count': 2,
            }),
            (0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'after',
                'start_count': 20,
                'start_type': 'month',
                'added_value': 20,
                'frequency': 'monthly',
                'action_with_unused_accruals': 'all',
                'accrual_validity': True,
                'accrual_validity_type': 'month',
                'accrual_validity_count': 3,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_monthly_expiring', {
            'can_be_carryover': True,
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '5',
            'accrued_gain_time': 'start',
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 1,
                'frequency': 'monthly',
                'first_day': 15,
                'action_with_unused_accruals': 'all',
                'accrual_validity': True,
                'accrual_validity_type': 'month',
                'accrual_validity_count': 2,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_yearly_start_max_carriedover_expiring', {
            'can_be_carryover': True,
            'carryover_date': 'other',
            'accrued_gain_time': 'start',
            'carryover_day': 20,
            'carryover_month': '9',
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 10,
                'frequency': 'yearly',
                'action_with_unused_accruals': 'all',
                'carryover_options': 'limited',
                'max_carriedover_duration': 5,
                'accrual_validity': True,
                'accrual_validity_type': 'month',
                'accrual_validity_count': 4,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_2_levels_biyearly_start_limited_expiring', {
            'can_be_carryover': True,
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '4',
            'accrued_gain_time': 'start',
            'level_ids': [(0, 0, {
                    'added_value_type': 'day',
                    'milestone_date': 'creation',
                    'added_value': 10,
                    'frequency': 'biyearly',
                    'action_with_unused_accruals': 'all',
                    'accrual_validity': True,
                    'accrual_validity_type': 'month',
                    'accrual_validity_count': 7,
                    'carryover_options': 'limited',
                    'max_carriedover_duration': 5,
                }), (0, 0, {
                    'added_value_type': 'day',
                    'milestone_date': 'after',
                    'start_count': 8,
                    'start_type': 'month',
                    'added_value': 15,
                    'frequency': 'biyearly',
                    'action_with_unused_accruals': 'all',
                    'carryover_options': 'limited',
                    'max_carriedover_duration': 10,
                },
            )],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_yearly_carryover_limited_expiring', {
            'can_be_carryover': True,
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '4',
            'level_ids': [(0, 0, {
                'added_value_type': 'day',
                'milestone_date': 'creation',
                'added_value': 10,
                'frequency': 'yearly',
                'action_with_unused_accruals': 'all',
                'carryover_options': 'limited',
                'max_carriedover_duration': 5,
                'accrual_validity': True,
                'accrual_validity_type': 'month',
                'accrual_validity_count': 5,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_yearly_start_max_leave_carryover_limited', {
            'transition_mode': 'immediately',
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'accrued_gain_time': 'start',
            'level_ids': [(0, 0, {
                "milestone_date": 'creation',
                "added_value": 21,
                "cap_accrued_time": True,
                "maximum_leave": 28,
                "frequency": "yearly",
                "action_with_unused_accruals": "all",
                "carryover_options": "limited",
                "max_carriedover_duration": 7,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_no_level_start_carryover_year_start', {
            'transition_mode': 'immediately',
            'can_be_carryover': True,
            'carryover_date': 'year_start',
            'accrued_gain_time': 'start',
            'work_entry_type_id': cls.work_entry_type.id,
        })
        calendar_without_hours = cls.env['resource.calendar'].create({
            'name': 'Calendar without working hours',
            'calendar_type': 'undefined',
            'attendance_ids': [],
        })
        cls.employee_without_calendar = cls.env['hr.employee'].create({
            'name': 'employee without calendar',
            'resource_calendar_id': calendar_without_hours.id,
        })
        _queue_accrual_plan('accrual_plan_hourly_work_time', {
            'is_based_on_worked_time': True,
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'milestone_date': 'after',
                'start_count': 1,
                'start_type': 'day',
                'added_value': 1,
                'added_value_type': 'hour',
                'frequency': 'hourly',
                'action_with_unused_accruals': 'all',
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        _queue_accrual_plan('accrual_plan_daily_hour', {
            'name': 'Accrual Plan For Test',
            'accrued_gain_time': 'end',
            'level_ids': [(0, 0, {
                'added_value_type': 'hour',
                'start_count': 0,
                'start_type': 'day',
                'added_value': 1,
                'frequency': 'daily',
            })],
            'work_entry_type_id': cls.work_entry_type_day.id,
        })
        cls.work_entry_type_absence_requires_alloc_half_day_day = _create_work_entry_type(work_entry_type_by_signature, {
            'name': 'Test Leave Type 2',
            'code': 'Test Leave Type 2',
            'count_as': 'absence',
            'requires_allocation': True,
            'allocation_validation_type': 'no_validation',
            'request_unit': 'half_day',
            'unit_of_measure': 'day',
        })
        level_vals = {
            'milestone_date': 'after',
            'accrual_validity': True,
            'accrual_validity_count': 6,
            'accrual_validity_type': 'month',
            'accrued_gain_time': 'start',
            'action_with_unused_accruals': 'all',
            'cap_accrued_time': True,
            'frequency': 'yearly',
            'carryover_options': 'limited',
            'max_carriedover_duration': 5,
        }
        _queue_accrual_plan('accrual_plan_4_lvls_start_max_leaves_carryover_limited_expiring', {
            'name': 'Test accrual plan',
            'accrued_gain_time': 'start',
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                    **level_vals,
                    'added_value': 20,
                    'milestone_date': 'creation',
                    'maximum_leave': 25,
                }), (0, 0, {
                    **level_vals,
                    'added_value': 21,
                    'start_count': 2,
                    'start_type': 'year',
                    'maximum_leave': 26,
                }), (0, 0, {
                    **level_vals,
                    'added_value': 22,
                    'start_count': 4,
                    'start_type': 'year',
                    'maximum_leave': 27,
                }), (0, 0, {
                    **level_vals,
                    'added_value': 23,
                    'start_count': 6,
                    'start_type': 'year',
                    'maximum_leave': 28,
                }),
            ],
            'work_entry_type_id': cls.work_entry_type_day.id,
        })
        _queue_accrual_plan('accrual_plan_monthly_start', {
            'name': '2 Days Every 1st of Month',
            'accrued_gain_time': 'start',
            'level_ids': [Command.create({
                'added_value': 2,
                'added_value_type': 'day',
                'frequency': 'monthly',
                'first_day': 1,
                'action_with_unused_accruals': 'all',
                'milestone_date': 'creation',
            })],
            'work_entry_type_id': cls.work_entry_type_hour_day.id,
        })
        cls.calendar_8h_per_day = cls.env['resource.calendar'].create({
            'name': 'Standard 40h Test Calendar',
            'hours_per_day': 8.0,
        })
        _queue_accrual_plan('accrual_plan_monthly_start_carryover_limited_expiring', {
            'name': 'Accrual Plan For Test',
            'accrued_gain_time': 'start',
            'carryover_date': 'other',
            'carryover_day': 1,
            'carryover_month': '11',
            'can_be_carryover': True,
            'level_ids': [(0, 0, {
                'added_value': 2,
                'added_value_type': 'day',
                'frequency': 'monthly',
                'milestone_date': 'creation',
                'action_with_unused_accruals': 'all',
                'carryover_options': 'limited',
                'max_carriedover_duration': 5,
                'accrual_validity': True,
                'accrual_validity_type': 'month',
                'accrual_validity_count': 1,
            })],
            'work_entry_type_id': cls.work_entry_type.id,
        })
        cls.work_entry_type_absence_requires_alloc_negativ = _create_work_entry_type(work_entry_type_by_signature, {
            'name': 'Test Accrual',
            'code': 'Test Accrual',
            'count_as': 'absence',
            'requires_allocation': 'yes',
            'allocation_validation_type': 'no_validation',
            'leave_validation_type': 'no_validation',
            'allows_negative': True,
            'max_allowed_negative': 2,
            'unit_of_measure': 'day',
        })
        cls.dummy_test_employee = cls.env['hr.employee'].create([{
            'name': 'Department Employee 1',
            'company_id': cls.company.id,
        }])
        cls.accrual_plan_daily_hour_work_time = cls.env['hr.leave.accrual.plan'].create({
            'name': 'Daily Worked Time Accrual',
            'work_entry_type_id': cls.work_entry_type_hour.id,
            'is_based_on_worked_time': True,
            'accrued_gain_time': 'end',
            'can_be_carryover': True,
            'carryover_date': 'allocation',
            'level_ids': [Command.create({
                'milestone_date': 'creation',
                'added_value': 5,
                'added_value_type': 'hour',
                'frequency': 'daily',
                'action_with_unused_accruals': 'all',
            })],
        })

        created_plans = cls.env['hr.leave.accrual.plan'].create([vals for _, vals in pending_accrual_plans])
        for (attr_name, _vals), accrual_plan in zip(pending_accrual_plans, created_plans):
            plan_signature = _get_accrual_plan_signature(accrual_plan)
            if plan_signature in accrual_plan_by_signature:
                raise AccrualPlanDuplicataError(
                    f'Accrual plan duplicata detected with accrual plan named:\n{accrual_plan_by_signature[plan_signature]}\nSignature:\n{plan_signature}\nPlease take a look at the description of the "_queue_accrual_plan" function')
            accrual_plan_by_signature[plan_signature] = accrual_plan.name
            setattr(cls, attr_name, accrual_plan)

    def _run_update_accrual_cron(self, target_date=None):
        self.env['hr.leave.allocation']._get_to_update_accrual_allocations()._update_accrual(target_date)

    def _get_period_days(self, start_date, end_date):
        """ Parameter `end_date` included """
        if not (len(start_date) == len(end_date) == 10):
            raise ArgumentsError('Expected a date (not a datetime) with the format YYYY-MM-DD!')
        return (parse_iso_date(end_date) - parse_iso_date(start_date)).days + 1

    def _assert_accrual_allocation_nbr_of_days_and_nextcall(self, allocation, assertions_by_date):
        """
        For each given tuple of the assertion, update the accrual at the given date,
        then assert the 'number_of_days' and the 'nextcall' of the allocation
        :param assertions: iterable of tuples with:
            - test date
            - ('number_of_days', 'nextcall') tuple
        """
        self._assert_accrual_allocation(allocation, assertions_by_date, ('number_of_days', 'nextcall'))

    def _build_create_leave_command(self, employee, work_entry_type):
        return (
            lambda date_from, date_to, approve=True:
                lambda: self._create_leave(employee, work_entry_type, date_from, date_to, validate=approve))

    def _assert_accrual_allocation(self, allocation, assertions, tested_fields):
        """ For each assertion, assert allocation `tested_fields` values after running accrual update for the given test date
            :param assertions: iterable of tuples with:
                - test date
                - iterable of the expected values matching `tested_fields`

            For each test date, run the accrual cron and assert field values.
            :param tested_fields: iterable of the name of the allocation fields to be tested
        """
        for target_date, *field_values in assertions:
            with freeze_time(target_date):
                self._run_update_accrual_cron()
                error_msg_suffix = f'Error on {target_date}'
                for field, expected_value in zip(tested_fields, field_values):
                    self.assertEqual(allocation[field], expected_value, f'{error_msg_suffix} - wrong value for field {field}')

    def _assert_get_allocation_data(self, allocation, allocation_values_by_date, tested_fields):
        """ Assert allocation and balance data from `get_allocation_data` for each test date.
            :param allocation_values_by_date: iterable of tuples with:
                - test date
                - iterable of the expected values matching `tested_fields`, or a callable

            If values are provided, run the accrual cron before asserting.
            If it's a callable, simply call it at the given date.
            "Durations" use the allocation request unit.
            The value for the field 'allocated_duration' should always be specified (give the work entry type allocated duration).
            If the value for the field 'remaining_leaves' is not specified, it will be considered equal to the 'allocated_duration' (usefull for test case with no leaves).
        """
        if 'allocated_duration' not in tested_fields:
            raise ArgumentsError('The field allocated_duration must be asserted!')

        work_entry_allocations = self.env['hr.leave.allocation'].with_context(active_test=False).search([
            ('employee_id', '=', allocation.employee_id.id),
            ('work_entry_type_id', '=', allocation.work_entry_type_id.id),
            ('accrual_plan_id', '!=', False),
            ('state', '=', 'validate'),
        ])
        self.assertEqual(work_entry_allocations, allocation, 'This test helper method only works if there is exactly one accrual allocation linked to the work entry type')

        work_entry_type = allocation.work_entry_type_id
        employee = allocation.employee_id
        for i, (target_date, *field_values) in enumerate(allocation_values_by_date):
            with freeze_time(target_date):
                if callable(field_values[0]):
                    field_values[0]()
                    continue

                self._run_update_accrual_cron()
                error_msg_suffix = f'On {target_date} - assertion {i}'
                expected_work_entry_type_remaining_leaves = None
                expected_work_entry_type_allocated_duration = None
                for field, expected_value in zip(tested_fields, field_values):
                    if field == 'allocated_duration':
                        expected_work_entry_type_allocated_duration = expected_value
                        continue
                    if field == 'remaining_leaves':
                        expected_work_entry_type_remaining_leaves = expected_value
                        continue
                    self.assertEqual(allocation[field], expected_value, f'{error_msg_suffix} - wrong value for field {field}')

                if expected_work_entry_type_allocated_duration is None:
                    raise ArgumentsError('Could not find the field "time_off_type_allocated_duration" in the assertion_structure.')

                if expected_work_entry_type_remaining_leaves is None:
                    expected_work_entry_type_remaining_leaves = expected_work_entry_type_allocated_duration

                work_entry_type_data = work_entry_type.get_allocation_data(employee, target_date)
                remaining_leaves = work_entry_type_data[employee][0][1]['remaining_leaves']
                leaves_taken = work_entry_type_data[employee][0][1]['leaves_taken']
                work_entry_duration = remaining_leaves + leaves_taken
                self.assertAlmostEqual(work_entry_duration, expected_work_entry_type_allocated_duration,
                    msg=f'{error_msg_suffix} - Incorrect allocated duration', delta=0.01)
                self.assertAlmostEqual(remaining_leaves, expected_work_entry_type_remaining_leaves,
                    msg=f'{error_msg_suffix} - Incorrect remaining leaves', delta=0.01)

    def _assert_get_allocation_data_future(self, allocation, assertions):
        """ Assert allocation and balance future data from get_allocation_data for each test date.
            :param allocation_values_by_date: iterable of tuples with:
                - test date
                - (allocated_duration, remaining leaves) tuple for the work entry type of the given allocation,
                using the unit `allocation.work_entry_type_id.unit_of_measure`
        """
        work_entry_type = allocation.work_entry_type_id
        employee = allocation.employee_id
        for i, (target_date, *assertion) in enumerate(assertions):
            if callable(assertion[0]):
                with freeze_time(target_date):
                    assertion[0]()
                    continue

            if len(assertion) == 2:
                expected_allocated_duration, expected_left_duration = assertion
            elif len(assertion) == 1:
                expected_allocated_duration = expected_left_duration = assertion[0]
            else:
                raise ArgumentsError(f'One assertion should be compose of 1 or 2 float values, got {assertion}')
            work_entry_type_data = work_entry_type.get_allocation_data(employee, target_date)
            remaining_leaves = work_entry_type_data[employee][0][1]['remaining_leaves']
            leaves_taken = work_entry_type_data[employee][0][1]['leaves_taken']
            work_entry_duration = remaining_leaves + leaves_taken
            error_msg_suffix = f'On {target_date} - Assertion {i}'
            self.assertAlmostEqual(remaining_leaves, expected_left_duration, msg=f'{error_msg_suffix} - Incorrect remaining leaves duration', delta=0.01)
            self.assertAlmostEqual(work_entry_duration, expected_allocated_duration, msg=f'{error_msg_suffix} - Incorrect allocated duration', delta=0.01)


    def test_consistency_between_cap_accrued_time_and_maximum_leave(self):
        accrual_plan = self.accrual_plan_hourly
        level = accrual_plan.level_ids
        level.maximum_leave = 10
        self.assertEqual(accrual_plan.level_ids.maximum_leave, 10)

        with self.assertRaises(UserError):
            level.maximum_leave = 0

        level.cap_accrued_time = False
        self.assertEqual(accrual_plan.level_ids.maximum_leave, 0)

    def test_accrual_unlink(self):
        """ Assert unlinking an accrual plan that is still linked to an allocation raises an error """
        accrual_plan = self.dummy_accrual_plan
        allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).with_context(allocation_skip_auto_approve=True).create({
            'name': 'Accrual allocation for employee',
            'accrual_plan_id': accrual_plan.id,
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': 0,
        })

        with self.assertRaises(ValidationError):
            accrual_plan.unlink()

        allocation.unlink()
        accrual_plan.unlink()


    def test_frequency_bimonthly(self):
        """ Assert number of days and nextcall are computed correctly for a one level accruing twice a month accrual plan """
        with freeze_time('2021-09-01'):
            accrual_plan = self.accrual_plan_bimonthly
            allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
                'name': 'Accrual allocation for employee',
                'accrual_plan_id': accrual_plan.id,
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': 0,
                'date_from': '2021-09-03',
            })
            self.assertEqual(allocation.nextcall, False)
            self.assertEqual(allocation.number_of_days, 0, 'There should be no days allocated yet.')

        self._assert_accrual_allocation_nbr_of_days_and_nextcall(allocation, (
            # The start of the first plan is in the future, nextcall should be False, no accrued days
            ('2021-09-01', 0, False),
            # Assert running the cron again doesn't change anything
            ('2021-09-01', 0, False),
            # Second day of the accrual plan is 15
            # Prorated: 09-04 -> 09-15 (not included)
            ('2021-09-15', duration := (14 - 3) / 14, date(2021, 10, 1)),
            # One day before the next accrual
            ('2021-09-30', duration, date(2021, 10, 1)),
            # First day of the accrual plan is 1, so there should be an full accrual for 09-15 -> 10-01 (not included)
            ('2021-10-01', duration + 1, date(2021, 10, 15)),
        ))


    def test_check_gain(self):
        """ Assert number of days and nextcall are computed correctly for 2 accrual allocations based on
            one level weekly accrual plans, one of the plan is based on work time, the other isn't
            Also take a leave
        """
        with freeze_time('2021-08-30'):
            attendances = []
            for index in range(5):
                attendances.append((0, 0, {
                    'hour_from': 8,
                    'hour_to': 12,
                    'dayofweek': str(index),
                }))
                attendances.append((0, 0, {
                    'hour_from': 13,
                    'hour_to': 17,
                    'dayofweek': str(index),
                }))
            calendar_emp = self.env['resource.calendar'].create({
                'name': '40 Hours',
                'attendance_ids': attendances,
            })

            # Get the same configuration as 'accrual_plan_based_on_worked_time', except it is not based on working time
            self.accrual_plan_weekly.level_ids[0].added_value = 5

            self.employee_emp.resource_calendar_id = calendar_emp.id
            allocation_not_worked_time = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
                'name': 'Accrual allocation for employee',
                'accrual_plan_id': self.accrual_plan_weekly.id,
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': 0,
                'state': 'confirm',
            })
            allocation_worked_time = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
                'name': 'Accrual allocation for employee',
                'accrual_plan_id': self.accrual_plan_based_on_worked_time.id,
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': 0,
                'state': 'confirm',
            })
            work_entry_type = self.work_entry_type_accrual_non_elligible_absence_day_day
            self._create_leave(self.employee_emp, work_entry_type, '2021-09-02', '2021-09-02', validate=True)
            self.assertFalse(allocation_not_worked_time.nextcall, 'There should be no nextcall set on the allocation.')
            self.assertFalse(allocation_worked_time.nextcall, 'There should be no nextcall set on the allocation.')
            self.assertEqual(allocation_not_worked_time.number_of_days, 0, 'There should be no days allocated yet.')
            self.assertEqual(allocation_worked_time.number_of_days, 0, 'There should be no days allocated yet.')

        # Running update on Monday (first accrual day)
        with freeze_time('2021-09-06'):
            self._run_update_accrual_cron()
            # First level starts on 2021-08-31 = Tuesday
            # 6 days out of the 7 days of the week (doesn't take the current day into account = 09-06)
            self.assertAlmostEqual(allocation_not_worked_time.number_of_days, not_work_time_duration := 6 / 7 * 5, 4)
            # Worked 3 days: Tuesday, Wednesday and Friday (Thursday is off: 09-02)
            # Saturday and Sunday aren't in the 'calendar_emp', they don't count
            self.assertAlmostEqual(allocation_worked_time.number_of_days, work_time_duration := 3)
            expected_nextcall = datetime.date(2021, 9, 13)
            self.assertEqual(allocation_not_worked_time.nextcall, expected_nextcall, 'The next call date of the cron should be the September 13th')
            self.assertEqual(allocation_worked_time.nextcall, expected_nextcall, 'The next call date of the cron should be the September 13th')

        # Running update on next Monday (second accrual day)
        with freeze_time('2021-09-13'):
            self._run_update_accrual_cron()
            self.assertAlmostEqual(allocation_not_worked_time.number_of_days, not_work_time_duration + 5, 4, 'There should be 9.2857 days allocated.')
            self.assertAlmostEqual(allocation_worked_time.number_of_days, work_time_duration + 5, 4, 'There should be 8 days allocated.')

            expected_nextcall = datetime.date(2021, 9, 20)
            self.assertEqual(allocation_not_worked_time.nextcall, expected_nextcall, 'The next call date of the cron should be September 20th')
            self.assertEqual(allocation_worked_time.nextcall, expected_nextcall, 'The next call date of the cron should be September 20th')

    def _test_accrual_allocation_number_of_days_with_leave(self, time_off_type, deducted):
        """ Assert number of days and nextcall are computed correctly for a one level daily accrual plan
            while taking a leave that is linked to a `work.entry.type` which is accrual allocation elligible or not
        """
        accrual_plan = self.based_on_work_time_accrual_plan_daily
        with freeze_time('2025-09-01'):  # Monday
            allocation_worked_time = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
                'name': 'Accrual allocation for employee',
                'accrual_plan_id': accrual_plan.id,
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': 0,
            })

        self._assert_accrual_allocation_nbr_of_days_and_nextcall(allocation_worked_time, (
            ('2025-09-01', 0, date(2025, 9, 2)),
            # Saturday: got 10 working days = 10 * 1d
            ('2025-09-13', 10, date(2025, 9, 14)),
        ))

        # Accrual elligible or not depending on the injected time_off_type
        with freeze_time('2025-09-13'):
            self._create_leave(self.employee_emp, time_off_type, '2025-09-16', '2025-09-18', validate=True)

        self._assert_accrual_allocation_nbr_of_days_and_nextcall(allocation_worked_time, {
            # On the next Saturday: got 15 working days deducted or not
            ('2025-09-20', 12 if deducted else 15, date(2025, 9, 21)),
        })


    def _assert_current_level(self, allocation, assertions):
        for target_date, expected_level in assertions.items():
            accrual_plan_level = allocation._get_current_accrual_plan_level_idx(parse_iso_date(target_date))[0]
            self.assertEqual(accrual_plan_level, expected_level)


    @freeze_time("2025-07-08")
    def test_accrual_transition_after_period(self):
        """ Test transition mode 'end_of_accrual' """
        accrual_plan = self.accrual_plan_2_lvls_weekly
        accrual_plan.transition_mode = 'end_of_accrual'
        allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
            'name': 'Accrual allocation for employee',
            'accrual_plan_id': accrual_plan.id,
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': 0,
        })
        first_level, second_level = accrual_plan.level_ids
        # Second level starts on 2025-07-18 (10 days later), but the 'transition_mode' is set to 'end_of_accrual',
        # so the first level will "end its period" before transition
        # ===> 2025-07-18 is a Friday, therefore the second level will start on 2025-07-21 (next Monday)
        self._assert_current_level(allocation, {
            '2025-07-08': None,
            # The first level starts 1 day after the date_from of the allocation: 2025-07-09
            '2025-07-09': first_level,
            # Theoritical level transition
            '2025-07-18': first_level,
            # Last day before level transition
            '2025-07-20': first_level,
            '2025-07-21': second_level,
            '2026-01-01': second_level,
        })


    def test_unused_accrual_carried_over_limit(self):
        """ Assert the number of days and the nextcall are computed correctly for an accrual allocation with:
            - Initial number of days set to 10
            - Daily accrual of 1 day
            - Accrues at the start of the period
            - Maximum of 25 leaves
            - Carryover limited to 15 days at year_start
        """
        with freeze_time('2021-12-15'):
            accrual_plan = self.accrual_plan_daily_max_leave_carryover_limited
            allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
                'name': 'Accrual allocation for employee',
                'accrual_plan_id': accrual_plan.id,
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': 10,
            })

        self._assert_accrual_allocation_nbr_of_days_and_nextcall(allocation, (
            # Nextcall unset because the start of the first level is in the future
            ('2021-12-15', 10, False),
            # First level start: nextcall should be set + first accrual
            ('2021-12-16', 11, date(2021, 12, 17)),
            # Last day before carryover
            ('2021-12-31', 25, date(2022, 1, 1)),
            # Assert max 15 days were carriedover + accrual of the first day of the year
            ('2022-01-01', 16, date(2022, 1, 2)),
        ))

    def test_period_prorata(self):
        """ Assert the number of days and the nextcall are computed correctly for an accrual allocation with:
            - Initial number of days set to 10
            - Accrues at the end of the period
            - With a level:
                - Starts at allocation
                - Accrues daily of 15 day
            - With another level:
                - Starts 4 months after the allocation (date_from)
                - Accrues biyearly of 10 days
        """
        accrual_plan = self.accrual_plan_biyearly_2_levels
        with freeze_time('2020-08-16'):
            allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
                'name': 'Accrual Allocation - Test',
                'accrual_plan_id': accrual_plan.id,
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': 0,
            })

        first_period_total_days = self._get_period_days('2020-07-01', '2020-12-31')
        self._assert_accrual_allocation_nbr_of_days_and_nextcall(allocation, (
            # Level transition -> accrual for the period using the first level
            ('2020-12-16', duration := 15 * self._get_period_days('2020-08-16', '2020-12-15') / first_period_total_days, date(2021, 1, 1)),
            # Second level accrual: same period from 2020-07-01 to 2020-12-31
            ('2021-01-01', duration := duration + 10 * self._get_period_days('2020-12-16', '2020-12-31') / first_period_total_days, date(2021, 7, 1)),
            # Second level accrual: 10 (for period 2021-01-01 - 2021-06-30)
            ('2021-07-01', duration := duration + 10, date(2022, 1, 1)),
            # Second level accrual: 10 (for period 2021-07-01 - 2021-12-31)
            ('2022-01-01', duration + 10, date(2022, 7, 1)),
        ))


    def test_yearly_cap(self):
        """ Assert combining `maximum_leave_yearly` and a `maximum_leave` works properly """
        work_entry_type = self.work_entry_type_absence_hour_hour
        accrual_plan = self.accrual_plan_hourly_max_leaves_capped_yearly

        with freeze_time('2024-12-25'):
            allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
                'name': 'Accrual allocation for employee',
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': work_entry_type.id,
                'accrual_plan_id': accrual_plan.id,
                'number_of_days': 0,
            })

        assertion_structure = {
            'number_of_days': 'float',
            'allocated_duration': 'float',
            'remaining_leaves': 'float',
        }
        self._assert_get_allocation_data(allocation, (
            # Assert yearly cap is respected (16 hours max)
            ('2024-12-31', 16 / self.hours_per_day, 16, 16),
        ), assertion_structure)

        with freeze_time('2024-12-30'):
            leave = self._create_leave(self.employee_emp, work_entry_type, '2024-12-27', '2024-12-27', 10, 12)
            self.assertEqual(allocation.leaves_taken, 2)
            self.assertEqual(leave.number_of_hours, 2)

        self._assert_get_allocation_data(allocation, (
            # Nothing more accrued because the yearly cap is reached
            ('2024-12-31', 16 / self.hours_per_day, 16, 14),
            # Assert the maximum leave is respected: the number_of_days is 24 (max available leaves) + 2 hours of the leave
            ('2025-01-06', 26 / self.hours_per_day, 26, 24),
        ), assertion_structure)

    @freeze_time("2023-04-24")
    def test_accrual_period_start(self):
        """ Assert everything goes smoothly when changing the accrual plan accruad gain time and then creating another,
            Running test on a Monday
        """
        accrual_plan = self.accrual_plan_weekly_5_max_leave
        allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
            'name': 'Accrual allocation for employee',
            'accrual_plan_id': accrual_plan.id,
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': 0,
        })

        self._assert_accrual_allocation_nbr_of_days_and_nextcall(allocation, (
            # Accruals should happen at the end of the period, on the next Monday
            ("2023-04-24", 0, date(2023, 5, 1)),
        ))

        with Form(accrual_plan) as plan_form:
            plan_form.accrued_gain_time = 'start'

        allocation = self._create_form_test_accrual_allocation(self.work_entry_type, '2023-04-24',
            self.employee_emp, accrual_plan, creator_user=self.user_hrmanager_id)
        self._assert_accrual_allocation_nbr_of_days_and_nextcall(allocation, (
            # Accruals happens at the start of the first level
            ("2023-04-24", 1, date(2023, 5, 1)),
        ))


    def test_accrual_carrover_other_period_end_multi_level(self):
        """ Assert the allocated days are computed correctly for a 3 levels accrual allocation
            that uses different maximum number of leave and carryover policy for each level
        """
        accrual_plan = self.accrual_plan_3_lvls_monthly_biyearly_yearly_carryover_policy_change
        with freeze_time("2023-04-04"):
            allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
                'name': 'Accrual allocation for employee',
                'accrual_plan_id': accrual_plan.id,
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': 9,
                'date_from': '2023-04-04',
            })

        self._assert_accrual_allocation_nbr_of_days_and_nextcall(allocation, (
            ("2023-04-04", 9, False),
            # Start of the first level
            ("2023-04-09", 9, date(2023, 5, 9)),
            # End of the first period of the first level: accrual happens
            ("2023-05-09", 10, date(2023, 6, 5)),
            # Carryover date: nothing changes
            ("2023-06-05", 10, date(2023, 6, 9)),
            # Accruals keep on going...
            ("2023-06-09", 11, date(2023, 7, 9)),
            # Day of the level transition, accrual of the last period of the first level
            # Maximum leaves of the first level reached
            ("2024-01-04", 15, date(2024, 2, 17)),
            # Second level first accrual
            ("2024-02-17", 10, date(2024, 6, 5)),
            # Carryover date: nothing changes
            ("2024-06-05", 10, date(2024, 9, 4)),
            # Level transition of the third level
            # The allocated duration is the same because of the maximum of the second level
            ("2024-09-04", 10, date(2025, 6, 5)),
            # All days are lost on carryover
            ("2025-06-05", 0, date(2025, 7, 15)),
            # First accrual for the third level
            ("2025-07-15", self._get_period_days("2024-09-04", "2025-07-14") / self._get_period_days("2024-07-15", "2025-07-14") * 12, date(2026, 6, 5)),
        ))

    @freeze_time('2023-09-01')
    def test_accrual_creation_on_anterior_date(self):
        accrual_plan = self.accrual_plan_weekly_carryover_lost

        # the duration is set by a onchange, let's use the form view to create the allocation
        with Form(self.env['hr.leave.allocation']) as form:
            form.name = 'Employee allocation'
            form.date_from = '2023-01-01'
            form.work_entry_type_id = self.work_entry_type
            form.accrual_plan_id = accrual_plan
            form.employee_id = self.employee_emp

        accrual_allocation = form.record
        accrual_allocation.action_approve()
        # The amount of days should be computed as if it was accrued since
        # the start date of the allocation.
        self.assertAlmostEqual(accrual_allocation.number_of_days, 34.0, places=0)
        self.assertFalse(accrual_allocation.last_accrual == accrual_allocation.date_from)
        self._run_update_accrual_cron()
        # The amount being already computed, the amount should stay the same after the cron
        # running on the same day.
        self.assertAlmostEqual(accrual_allocation.number_of_days, 34.0, places=0)

    @freeze_time("2023-12-31")
    def test_future_accrual_time(self):
        """ Check that the carryover is processed correctly when the 'added_value_type' is set to 'hour' """
        work_entry_type = self.work_entry_type_absence_hour_hour
        accrual_plan = self.accrual_plan_monthly_hour
        allocation = self.env['hr.leave.allocation'].create({
            'name': 'Accrual allocation for employee',
            'accrual_plan_id': accrual_plan.id,
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': work_entry_type.id,
            'number_of_days': 1 / self.hours_per_day,
        })
        self._assert_get_allocation_data_future(allocation, (
            # First level starts on 2024-01-01 and first period end is 2024-02-01
            ('2024-01-01', 1, 1),
            # Accruals keep going on monthly...
            ('2024-02-01', 2, 2),
            ('2024-03-01', 3, 3),
        ))
        self._create_leave(self.employee_emp, work_entry_type, '2024-02-05', '2024-02-05', 10, 11)
        self._assert_get_allocation_data_future(allocation, (
            ('2024-01-01', 1, 1),
            ('2024-02-01', 2, 2),
            # The 1 day leave is taken into account, the remaining leaves should decrease
            ('2024-02-05', 2, 1),
            ('2024-03-01', 3, 2),
        ))

    def test_added_type_during_onchange(self):
        """ The purpose is to test whether the value of the `added_value_type`
            field is correctly propagated from the first level to the second
            during creation on the dialog form view.
        """
        accrual_plan = self.accrual_plan_monthly_carryover_all
        # Simulate the onchange of the dialog form view
        # Trigger the `_compute_added_value_type` method (with virtual records)
        form = Form(accrual_plan)
        with form.level_ids.new() as level:
            self.assertEqual(level.added_value_type, 'hour')


    @freeze_time("2024-01-01")
    def test_accrual_leaves_cancel_cron(self):
        """ Assert `hr.leave._cancel_invalid_leaves` changes the `state` of a leave that is not affordable
            by an accrual plan, taking the `work.entry.type` `allows_negative` parameter into account
        """
        self.env['hr.leave.allocation'].create([{
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type_no_negative.id,
                'accrual_plan_id': self.accrual_plan_period_end_monthly_max_carryover_year_start_no_negative.id,
                'number_of_days': 1,
            }, {
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type_negative.id,
                'accrual_plan_id': self.accrual_plan_period_end_monthly_max_carryover_year_start_negative.id,
                'number_of_days': 1,
            },
        ])

        excess_leave = self._create_leave(self.employee_emp, self.work_entry_type_no_negative, '2024-01-05', '2024-01-05')
        allowed_negative_leave = self._create_leave(self.employee_emp, self.work_entry_type_negative, '2024-01-12', '2024-01-12')

        # As accrual allocation don't take into account future leaves,
        # it should be possible to take both leaves.
        self._create_leave(self.employee_emp, self.work_entry_type_no_negative, '2024-01-04', '2024-01-04')
        self._create_leave(self.employee_emp, self.work_entry_type_negative, '2024-01-11', '2024-01-11')
        self.env.flush_all()

        self.env['hr.leave']._cancel_invalid_leaves()

        # Since both leave are outside an allocation validity,
        # they are detected as discrepancies. However, the
        # leave that is not exceeding the negative amount should be kept
        # as it is valid according to the configuration.
        self.assertEqual(excess_leave.state, 'cancel')
        self.assertEqual(allowed_negative_leave.state, 'validate')

        self._create_leave(self.employee_emp, self.work_entry_type_negative, '2024-01-10', '2024-01-10')

        self.env['hr.leave']._cancel_invalid_leaves()

        # The last added leave creates a discrepancy that exceeds the
        # maximum amount allowed in negative.
        self.assertEqual(allowed_negative_leave.state, 'cancel')


    @freeze_time('2024-01-01')
    def test_validate_leaves_with_more_days_than_allocation(self):
        """ Assert taking leave without having enough allocation raises error """
        self.env['hr.leave.allocation'].create({
            'name': 'Accrual allocation for employee',
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'number_of_days': 1,
        })

        # Should explode because the allocation doesn't give enough day to cover the entire leave
        with self.assertRaisesRegex(ValidationError, ' does not have a valid allocation for the leave type '):
            self._create_leave(self.employee_emp, self.work_entry_type, '2024-01-09', '2024-01-12')

        # Number of days given by the allocation is 1 -> enough credits -> no error
        leave = self._create_leave(self.employee_emp, self.work_entry_type, '2024-01-09 08:00:00', '2024-01-09 17:00:00', validate=True)

        leave.action_refuse()
        leave.write({
            'request_date_from': '2024-01-09',
            'request_date_to': '2024-01-12',
        })
        # Should explode because the allocation doesn't give enough day to cover the entire leave
        with self.assertRaisesRegex(ValidationError, ' does not have a valid allocation for the leave type '):
            leave.action_approve()

    def test_compute_allocation_days_after_adding_employee(self):
        """ Assert changing the employee of an accrual allocation updates the `number_of_days`
            according to its attendances (with a plan based on work time)
        """
        accrual_plan = self.accrual_plan_daily_carryover_year_start_all_work_time

        with freeze_time('2024-08-19'):
            attendances = []
            for index in range(3):
                attendances.extend([
                    (0, 0, {
                        'hour_from': 8,
                        'hour_to': 10,
                        'dayofweek': str(index),
                    }),
                    (0, 0, {
                        'hour_from': 11,
                        'hour_to': 13,
                        'dayofweek': str(index),
                    }),
                ])
            calendar_emp = self.env['resource.calendar'].create({
                'name': '20 Hours',
                'attendance_ids': attendances,
            })
            self.employee_hrmanager.resource_calendar_id = calendar_emp.id
            accrual_allocation = self._create_form_test_accrual_allocation(
                self.work_entry_type, '2024-08-07', self.employee_emp, accrual_plan, creator_user=self.user_hrmanager, skip_auto_approve=True)
            # First level starts on 08-08, which is a Thursday, so the guy gets 2 days for that week (Thursday and Friday),
            # plus 5 days for the next week ('til 08-17 included which is a Friday)
            self.assertEqual(accrual_allocation.number_of_days, 7.0)

            with Form(accrual_allocation) as alloc_form:
                alloc_form.employee_id = self.employee_hrmanager

            # Only 3 days of attendances for the second week of August for that employee: 12, 13 and 14
            self.assertEqual(accrual_allocation.number_of_days, 3.0)


    def test_carried_over_days_expiry_date_computation_4(self):
        """ Assert the carryover of the accrual allocation is computed correclty
            while modifying the carryover month of the accrual plan
        """
        accrual_plan = self.accrual_plan_monthly_expiring
        with freeze_time('2023-01-15'):
            allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager_id).create({
                'name': 'Accrual allocation for employee',
                'accrual_plan_id': accrual_plan.id,
                'employee_id': self.employee_emp.id,
                'work_entry_type_id': self.work_entry_type.id,
                'number_of_days': 0,
            })

        assertions_structure = ('carried_over_days_expiration_date', 'number_of_days', 'nextcall')
        self._assert_accrual_allocation(allocation, (
            ('2023-04-30', False, 4, date(2023, 5, 1)),
            # Carryover date: set the expiration date accordingly
            ('2023-05-01', date(2023, 7, 1), 4, date(2023, 5, 15)),
        ), assertions_structure)

        # The expiration date should be reset because today < carryover < expiration
        with freeze_time('2024-05-01'):
            accrual_plan.carryover_month = '6'

        self._assert_accrual_allocation(allocation, (
            # New carryover date: reset the expiration date
            ('2023-06-01', expiration := date(2023, 8, 1), 5, date(2023, 6, 15)),
            ('2023-06-15', expiration, 6, date(2023, 7, 15)),
            ('2023-07-15', expiration, 7, date(2023, 8, 1)),
            # On carryover date, there was 5 allocated days (make them expire)
            ('2023-08-01', expiration, 2, date(2023, 8, 15)),
            # Accruals keep on going
            ('2023-08-15', expiration, 3, date(2023, 9, 15)),
        ), assertions_structure)

        # Set the carryover to a closer date
        with freeze_time('2023-09-01'):
            accrual_plan.carryover_month = '1'

        self._assert_accrual_allocation(allocation, (
            ('2023-12-15', expiration, 7, date(2024, 1, 1)),
            # New carryover date, expiration date is set
            ('2024-01-01', expiration := date(2024, 3, 1), 7, date(2024, 1, 15)),
            ('2024-01-15', expiration, 8, date(2024, 2, 15)),
            ('2024-02-15', expiration, 9, date(2024, 3, 1)),
            # Expiration date
            ('2024-03-01', expiration, 2, date(2024, 3, 15)),
        ), assertions_structure)


    @freeze_time('2024-11-25')
    def test_accrual_unused_accrual_reset_to_lost(self):
        """ Assert `get_allocation_data` correctly computes the future balance of a `work.entry.type` linked
            to an accrual allocation that accrues yearly at the start of the period, when all days are lost
            on carryover date
            Also assert creating the accrual plan only level using a form works
        """
        accrual_plan = self.accrual_plan_no_level_start_carryover_year_start

        plan = self.env["hr.leave.accrual.level"].create({
            "accrual_plan_id": accrual_plan.id,
        })

        with Form(plan) as f:
            f.added_value = 21
            f.frequency = 'yearly'
            f.yearly_day = "1"
            f.cap_accrued_time = True
            f.maximum_leave = 28
            f.start_count = 0
            # Set a maximum carry-over
            f.action_with_unused_accruals = 'all'
            f.carryover_options = 'limited'
            f.max_carriedover_duration = 7
            # Set it back to 'lost'
            f.action_with_unused_accruals = 'lost'

        allocation = self._create_form_test_accrual_allocation(self.work_entry_type, '2024-01-01', self.employee_emp,
            accrual_plan, creator_user=self.user_hrmanager)

        self._assert_get_allocation_data_future(allocation, (
            ('2025-01-01', 21, 21),
            ('2026-01-01', 21, 21),
            # Take a 15 days leave
            ('2024-11-25', lambda:
                self._create_leave(self.employee_emp, self.work_entry_type, '2024-10-07', '2024-10-25', validate=True)),
            # total_allocated_duration: remaining leaves + taken leaves
            ('2025-01-01', 21 + 15, 21),
            ('2026-01-01', 21 + 15, 21),
        ))


    def test_accrual_allocation_constraint_1(self):
        """ Assert bimonthly frequency `first_day` and `second_day` constraint works properly
        """
        with self.assertRaisesRegex(ValidationError, 'The first day must be lower than the second day.'):
            self.env['hr.leave.accrual.plan'].create({
                'name': 'Accrual Plan with no carryover',
                'work_entry_type_id': self.work_entry_type.id,
                'accrued_gain_time': 'start',
                'carryover_date': 'year_start',
                'level_ids': [Command.create({
                    'frequency': 'bimonthly',
                    'first_day': '20',
                    'second_day': '3',
                })],
            })


    def test_accrual_plan_end_carryover_expiring_3_months(self):
        """ Same test than `test_accrual_plan_start_carryover_expiring_3_months`, but for an
            accrual plan that grants days at the end of the month.
        """
        with freeze_time('2025-07-01'):
            allocation = self._create_form_test_accrual_allocation(
                self.work_entry_type_day, '2025-07-01', self.employee_emp, self.accrual_plan_end1)

        self._assert_get_allocation_data(allocation, (
                # 11 months  =>  11 accruals as "accrued_gain_time" is "end"  =>  11 * 1 (first level) = 11
                ('2026-06-01', expected_nbr_of_days := 11, 0),
                # Another monthly accrual
                # Do not include the 1 accrued day for 2026-07-01 for the expiring days
                # (otherwise it would be like wasting the days the employee earned trough the last month)
                ('2026-07-01', expected_nbr_of_days := expected_nbr_of_days + 1, 11),
                # The day before 12 days should expire + level transition -> 1 accrual from first level,
                # and another one from the second level (1 + 2)
                ('2026-09-30', expected_nbr_of_days := expected_nbr_of_days + 3, 11),
                # Carryover expires + new monthly accrual
                ('2026-10-01', expected_nbr_of_days := expected_nbr_of_days - 11 + 2, 11),
                # Accrual keeps going
                ('2026-11-01', expected_nbr_of_days + 2, 11),
            ), ('allocated_duration', 'previous_carryover_number_of_days'),
        )


    def _test_get_allocation_future_leaves_regular(self, regular_before):
        """ Assert `_get_allocation_data` computes properly the future `work.entry.type` balance while taking multiple leaves
            :param regular_before: set the `date_from` of the regular allocation before the `date_from` of the accrual allocation
        """
        work_entry_type_day = self.work_entry_type_day
        if regular_before:
            with freeze_time('2018-01-01'):
                self._create_form_test_regular_allocation(work_entry_type_day, '2018-01-01', self.employee_emp, 10)

        with freeze_time('2019-01-01'):
            accrual_plan = self.accrual_plan_monthly_end_max_leaves
            accrual_allocation = self._create_form_test_accrual_allocation(work_entry_type_day, '2019-01-01', self.employee_emp, accrual_plan)

        if not regular_before:
            with freeze_time('2020-01-01'):
                self._create_form_test_regular_allocation(work_entry_type_day, '2020-01-01', self.employee_emp, 10)

        create_leave_command = self._build_create_leave_command(self.employee_emp, work_entry_type_day)
        with freeze_time('2022-01-01'):
            self._run_update_accrual_cron()
            self._assert_get_allocation_data(accrual_allocation, (
                # Accrual allocatin maximum is reached (10d) + 10d for the regular allocation
                ('2022-01-01', 20, 20),
                ('2022-02-01', 20, 20),
                # 2x10 days leave
                ('2022-01-01', create_leave_command('2022-01-03', '2022-01-14')),
                ('2022-01-01', create_leave_command('2023-01-02', '2023-01-13')),
                # Assert nothing changed ('cause the leaves are in the future)
                ('2022-01-01', 20, 20),
                # The 2 leaves should be covered by the the accrual allocation => 10 days left (regular allocation) + 2 days accrual
                # Until '2023-01-01', the 'number_of_days' should be stuck to 30:
                # - 10 days regular alloc
                # - 20 days accrual alloc (max 10 leaves, but 10 leaves were taken)
                ('2023-01-01', 30, 20),
                ('2023-02-01', 32, 12),
                # 10 days leaves that shouldn't be taken into account in this test
                ('2022-01-01', create_leave_command('2023-10-06', '2023-10-17')),
                ('2023-02-01', 32, 12),
            ),
            ('allocated_duration', 'remaining_leaves'),
        )


    def test_get_allocation_future_leaves_regular2(self):
        self._test_get_allocation_future_leaves_regular(regular_before=True)


    @freeze_time("2024-01-01")
    def test_accrual_leaves_cancel_cron_with_refused_allocation(self):
        """ Test that the `_cancel_invalid_leaves` cron cancels a leave that is linked to a work entry
            type having only a refused accrual allocation
        """
        work_entry_type = self.work_entry_type_absence_requires_alloc_negativ
        accrual_plan = self.dummy_accrual_plan
        accrual_plan.update({'work_entry_type_id': work_entry_type.id})
        allocation = self.env['hr.leave.allocation'].create({
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': work_entry_type.id,
            'accrual_plan_id': accrual_plan.id,
            'number_of_days': 1,
        })

        leave = self._create_leave(self.employee_emp, work_entry_type, '2024-01-05', '2024-01-05')

        allocation.action_refuse()
        self.env['hr.leave']._cancel_invalid_leaves()
        self.assertEqual(leave.state, 'cancel')


    @freeze_time('2026-01-01')
    def test_department_accrual_allocation(self):
        """ Assert that `number_of_days` is computed properly on the allocation generated through
            a multi employee accrual allocation
        """
        employees = self.dummy_test_employee | self.employee_emp
        multi_employee_allocation = self.env['hr.leave.allocation.generate.multi.wizard'].create({
            'name': 'Multi-Allocation',
            'employee_ids': [Command.link(employee.id) for employee in employees],
            'work_entry_type_id': self.work_entry_type_day.id,
            'date_from': '2026-01-01',
            'accrual_plan_id': self.accrual_plan_yearly_max_carriedover_days_start.id,
        })

        multi_employee_allocation.action_generate_allocations()

        children_allocations = self.env['hr.leave.allocation'].search(
            [('employee_id', 'in', employees.ids)])
        self.assertEqual(len(children_allocations), 2)
        self.assertEqual(children_allocations[0].number_of_days, 21.0)
        self.assertEqual(children_allocations[1].number_of_days, 21.0)


    @freeze_time('2026-09-01')
    def test_accrual_allocation_from_working_schedule(self):
        attendances = []
        for index in range(5):
            attendances.append((0, 0, {
                'hour_from': 8,
                'hour_to': 12,
                'dayofweek': str(index),
            }))
            attendances.append((0, 0, {
                'hour_from': 13,
                'hour_to': 18,
                'dayofweek': str(index),
            }))
        calendar_emp = self.env['resource.calendar'].create({
            'name': '45 Hours',
            'attendance_ids': attendances,
            'leave_accrual_plan_id': self.accrual_plan_monthly_end.id,
        })
        test_employee = self.env['hr.employee'].create({
            'name': 'John Doe',
            'date_version': '2026-01-01',
            'contract_date_start': '2026-01-01',
            'resource_calendar_id': calendar_emp.id,
        })
        created_allocation = self.env['hr.leave.allocation'].search([
            ('employee_id', '=', test_employee.id),
        ])
        self.assertEqual(len(created_allocation), 1, "An accrual allocation should be created for the employee based on their working schedule.")
        self.assertEqual(created_allocation.accrual_plan_id, self.accrual_plan_monthly_end)
        self.assertEqual(created_allocation.number_of_days, 17)
        self.assertEqual(created_allocation.date_to, False)

        test_employee.contract_date_end = '2026-08-31'
        test_employee.create_version({
            'date_version': '2026-09-01',
        })
        self.assertEqual(created_allocation.date_to, datetime.date(2026, 8, 31))
        created_allocation = self.env['hr.leave.allocation'].search([
            ('employee_id', '=', test_employee.id),
        ])
        self.assertEqual(len(created_allocation), 2, "Another accrual allocation should be created for the employee based on their working schedule.")

    def test_accrual_allocation_on_yearly_anniversary_date(self):
        accrual_plan = self.dummy_accrual_plan
        accrual_plan.update({'level_ids': [(0, 0, {
            'added_value': 20,
            'added_value_type': 'day',
            'frequency': 'yearly',
            'yearly_option': 'anniversary',
            'milestone_date': 'creation',
            'action_with_unused_accruals': 'all',
            'carryover_options': 'unlimited',
            'accrual_validity': False,
        })]})

        allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager).create({
            'name': 'Yearly Accrual',
            'accrual_plan_id': accrual_plan.id,
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': date(2026, 9, 21),
            'number_of_days': 0,
        })

        self._assert_get_allocation_data(allocation, (
            ('2026-09-21', 0),
            ('2027-09-20', 0),
            ('2027-09-21', 20),
            ('2028-09-20', 20),
            ('2028-09-21', 40),
        ), ('allocated_duration',))

    def test_accrual_allocation_on_monthly_anniversary_date(self):
        accrual_plan = self.dummy_accrual_plan
        accrual_plan.update({'level_ids': [(0, 0, {
            'added_value': 2,
            'added_value_type': 'day',
            'frequency': 'monthly',
            'monthly_option': 'anniversary',
            'milestone_date': 'creation',
            'action_with_unused_accruals': 'all',
            'carryover_options': 'unlimited',
            'accrual_validity': False,
        })]})
        allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager).create({
            'name': 'Monthly Accrual',
            'accrual_plan_id': accrual_plan.id,
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': date(2026, 9, 21),
            'number_of_days': 0,
        })

        self._assert_get_allocation_data(allocation, (
            ('2026-09-21', 0),
            ('2026-10-20', 0),
            ('2026-10-21', 2),
            ('2027-09-21', 24),
        ), ('allocated_duration',))

    def test_accrual_allocation_on_weekly_anniversary_date(self):
        accrual_plan = self.dummy_accrual_plan
        accrual_plan.update({'level_ids': [(0, 0, {
            'added_value': 1,
            'added_value_type': 'day',
            'frequency': 'weekly',
            'weekly_option': 'anniversary',
            'milestone_date': 'creation',
            'action_with_unused_accruals': 'all',
            'carryover_options': 'unlimited',
            'accrual_validity': False,
        })]})
        allocation = self.env['hr.leave.allocation'].with_user(self.user_hrmanager).create({
            'name': 'Weekly Accrual',
            'accrual_plan_id': accrual_plan.id,
            'employee_id': self.employee_emp.id,
            'work_entry_type_id': self.work_entry_type.id,
            'date_from': date(2026, 9, 21),
            'number_of_days': 0,
        })

        self._assert_get_allocation_data(allocation, (
            ('2026-09-21', 0),
            ('2026-09-27', 0),
            ('2026-09-28', 1),
            ('2026-10-04', 1),
            ('2026-10-05', 2),
            ('2027-01-01', 14),
        ), ('allocated_duration',))


