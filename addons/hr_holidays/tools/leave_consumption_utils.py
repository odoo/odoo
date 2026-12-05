from collections import defaultdict
from odoo.tools.float_utils import float_compare


# Allocations are stored in days and read back with a rounded average of hours per day, which
# leaves small residues (6 days * 6.33333 h = 37.99998 h instead of 38 h). A gap below this
# precision (0.0005: about 2 seconds in hours, 14 seconds in days on 8 hours days) is not a
# real shortage and must not refuse a time off (see test_allocations).
LEAVE_CONSUMPTION_PRECISION = 3


class AllocationConsumedData:
    def __init__(self):
        self.data = defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: 0))))

    def init_allocation_data(self, allocation, work_entry_type=None, employee=None, day_allocated_duration=None, hour_allocated_duration=None):
        consumed_leaves = {}
        work_entry_type = work_entry_type or allocation.work_entry_type_id
        employee = employee or allocation.employee_id
        day_allocated_duration = allocation.number_of_days if allocation else 0
        hour_allocated_duration = allocation.number_of_hours if allocation else 0
        for unit, duration in (('day', day_allocated_duration), ('hour', hour_allocated_duration)):
            consumed_leaves.update({
                f'{unit}_max_leaves': duration,
                f'{unit}_virtual_remaining_leaves': duration,
                f'{unit}_remaining_leaves': duration,
                f'{unit}_virtual_leaves_taken': 0,
                f'{unit}_leaves_taken': 0,
                f'{unit}_accrual_diff': 0,
            })
        self.data[employee][work_entry_type][allocation] = consumed_leaves

    def consume_value(self, value, allocation, leave, unit, work_entry_type=None, employee=None):
        if allocation:
            work_entry_type = allocation.work_entry_type_id
            employee = allocation.employee_id
        allocation_consumed_data = self.data[employee][work_entry_type][allocation]
        allocation_consumed_data[f'{unit}_virtual_leaves_taken'] += value
        allocation_consumed_data[f'{unit}_virtual_remaining_leaves'] -= value
        if leave.state == 'validate':
            allocation_consumed_data[f'{unit}_leaves_taken'] += value
            allocation_consumed_data[f'{unit}_remaining_leaves'] -= value

    def consume_leave(self, type_remaining, secondary_remaining, overlapping_duration, allocation, leave):
        allocation_consumed_data = self.data[allocation.employee_id][allocation.work_entry_type_id][allocation]
        remaining_after = {}
        for unit in ('hour', 'day'):
            if allocation.work_entry_type_id.unit_of_measure == unit == 'hour' \
                    or (allocation.work_entry_type_id.unit_of_measure != 'hour' and unit == 'day'):
                remaining = type_remaining
                entry = 'type_unit'
            else:
                remaining = secondary_remaining
                entry = 'secondary_unit'
            consumed_time = min(
                overlapping_duration[unit],
                allocation_consumed_data[f'{unit}_virtual_remaining_leaves'],
                remaining,
            )
            # The balance can be negative, see the use of 'consume_value' in '_get_consumed_leaves'
            if float_compare(consumed_time, 0, LEAVE_CONSUMPTION_PRECISION) <= 0:
                remaining_after[entry] = 0
                continue
            self.consume_value(consumed_time, allocation, leave, unit)
            remaining_after[entry] = consumed_time
        return remaining_after['type_unit'], remaining_after['secondary_unit']

    def update_allocations_balance(self, allocations_data, updated_allocations_data):
        for allocation in updated_allocations_data:
            if not allocation.accrual_plan_id:
                continue
            allocation_data = allocations_data[allocation]
            updated_allocation_data = updated_allocations_data[allocation]
            accrual_diff = updated_allocation_data['allocated_duration'] - allocation_data['allocated_duration']
            if not accrual_diff:
                continue
            allocation_consumed_data = self.data[allocation.employee_id][allocation.work_entry_type_id][allocation]
            for unit in ('day', 'hour'):
                converted_accrual_diff = allocation._convert_from_type_request_unit(accrual_diff, unit, allocation_data)
                for field in ('max_leaves', 'virtual_remaining_leaves', 'remaining_leaves', 'accrual_diff'):
                    allocation_consumed_data[f'{unit}_{field}'] += converted_accrual_diff
