# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import api, fields, models
from odoo.tools import SQL


class HrLeaveEmployeeTypeReport(models.Model):
    _name = 'hr.leave.employee.type.report'
    _description = 'Time Off Summary / Report'
    _auto = False
    _order = "employee_id"

    employee_id = fields.Many2one('hr.employee', string="Employee", readonly=True)
    active_employee = fields.Boolean(readonly=True)
    number_of_days = fields.Float('Number of Days', readonly=True, aggregator="sum")
    number_of_hours = fields.Float('Number of Hours', readonly=True, aggregator="sum")
    department_id = fields.Many2one('hr.department', string='Department', readonly=True)
    manager_id = fields.Many2one(related="employee_id.parent_id", string="Manager", readonly=True)
    job_id = fields.Many2one(related="employee_id.current_version_id.job_id", string="Job Position", readonly=True)
    working_schedule = fields.Many2one(
        related="employee_id.current_version_id.resource_calendar_id",
        string="Working Schedule", readonly=True)
    work_entry_type_id = fields.Many2one("hr.work.entry.type", string="Time Type", readonly=True)
    holiday_status = fields.Selection([
        ('allocated', 'Allocated'),
        ('left', 'Left'),
    ])
    company_id = fields.Many2one('res.company', string="Company", readonly=True)

    @property
    def _table_sql(self) -> SQL:
        report_records = self._get_report_records()
        return self._generate_report_query(report_records)

    def _get_report_records(self):
        target_date = fields.Date.context_today(self)
        employees_by_work_entry_type = self._get_report_scope(target_date)
        if not employees_by_work_entry_type:
            return []

<<<<<<< 09e482c7a38027dcf11d2b065427952075871221
        relevant_types_by_employee = defaultdict(set)
        all_employee_ids = set()
        for work_entry_type_id, employee_ids in employees_by_work_entry_type.items():
            for employee_id in employee_ids:
                relevant_types_by_employee[employee_id].add(work_entry_type_id)
                all_employee_ids.add(employee_id)
||||||| 98e979869aeda0269bb6837f868ce9965bdc3d19
                /* Base allocations with overlap group detection */
                base_allocations as (
                    SELECT
						allocation.id as allocation_id,
						allocation.employee_id as employee_id,
						employee.active as active_employee,
						allocation.number_of_days as number_of_days,
						allocation.number_of_hours as number_of_hours,
						v.department_id as department_id,
						allocation.work_entry_type_id as work_entry_type_id,
						allocation.state as state,
						allocation.date_from as date_from,
						allocation.date_to as date_to,
						allocation.employee_company_id as company_id,
                        wet.allows_negative as allows_negative,
						CASE
							WHEN allocation.date_from > MAX(COALESCE(allocation.date_to, 'infinity'::date)) OVER (
								PARTITION BY allocation.employee_id, allocation.work_entry_type_id
								ORDER BY allocation.date_from, allocation.id
								ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
							)
							THEN 1
							ELSE 0
						END as is_new_group
                    FROM hr_leave_allocation allocation
                    JOIN hr_employee employee ON (allocation.employee_id = employee.id)
                    JOIN hr_work_entry_type wet ON (allocation.work_entry_type_id = wet.id)
                    LEFT JOIN hr_version v ON v.id = employee.current_version_id
                    WHERE allocation.state = 'validate'
                ),
=======
                /* Base allocations with overlap group detection */
                base_allocations as (
                    SELECT
						allocation.id as allocation_id,
						allocation.employee_id as employee_id,
						employee.active as active_employee,
						allocation.number_of_days as number_of_days,
						allocation.number_of_hours as number_of_hours,
						v.department_id as department_id,
						allocation.work_entry_type_id as work_entry_type_id,
						allocation.state as state,
						allocation.date_from as date_from,
						allocation.date_to as date_to,
						allocation.employee_company_id as company_id,
                        wet.allows_negative as allows_negative,
                        wet.unit_of_measure as unit_of_measure,
						CASE
							WHEN allocation.date_from > MAX(COALESCE(allocation.date_to, 'infinity'::date)) OVER (
								PARTITION BY allocation.employee_id, allocation.work_entry_type_id
								ORDER BY allocation.date_from, allocation.id
								ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
							)
							THEN 1
							ELSE 0
						END as is_new_group
                    FROM hr_leave_allocation allocation
                    JOIN hr_employee employee ON (allocation.employee_id = employee.id)
                    JOIN hr_work_entry_type wet ON (allocation.work_entry_type_id = wet.id)
                    LEFT JOIN hr_version v ON v.id = employee.current_version_id
                    WHERE allocation.state = 'validate'
                ),
>>>>>>> 5af724cad35ebe8d4a04ea0de590ef1ea407941f

        work_entry_types = self.env['hr.work.entry.type'].browse(employees_by_work_entry_type.keys())
        employees = self.env['hr.employee'].browse(all_employee_ids)

<<<<<<< 09e482c7a38027dcf11d2b065427952075871221
        allocations_leaves_consumed, to_recheck = employees._get_consumed_leaves(work_entry_types, target_date)
||||||| 98e979869aeda0269bb6837f868ce9965bdc3d19
                /* FIFO-ordered allocations with cumulative sums within each overlap group */
                ordered_allocations as (
                    SELECT
						ga.allocation_id as allocation_id,
						ga.employee_id as employee_id,
						ga.active_employee as active_employee,
						ga.number_of_days as number_of_days,
						ga.number_of_hours as number_of_hours,
						ga.department_id as department_id,
						ga.work_entry_type_id as work_entry_type_id,
						ga.state as state,
						ga.date_from as date_from,
						ga.date_to as date_to,
						ga.company_id as company_id,
                        ga.allows_negative as allows_negative,
						ga.overlap_group as overlap_group,
                        LEAD(ga.allocation_id) OVER (
                            PARTITION BY ga.employee_id, ga.work_entry_type_id, ga.overlap_group
                            ORDER BY ga.date_from, ga.allocation_id
                        ) IS NULL as is_last,
						ROW_NUMBER() OVER (
							PARTITION BY ga.employee_id, ga.work_entry_type_id, ga.overlap_group
							ORDER BY ga.date_from, ga.allocation_id
						) as fifo_rank,
						SUM(ga.number_of_days) OVER (
							PARTITION BY ga.employee_id, ga.work_entry_type_id, ga.overlap_group
							ORDER BY ga.date_from, ga.allocation_id
							ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
						) as cumulative_allocated_days,
						SUM(ga.number_of_hours) OVER (
							PARTITION BY ga.employee_id, ga.work_entry_type_id, ga.overlap_group
							ORDER BY ga.date_from, ga.allocation_id
							ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
						) as cumulative_allocated_hours
                    FROM grouped_allocations ga
                ),
=======
                /* FIFO-ordered allocations with cumulative sums within each overlap group */
                ordered_allocations as (
                    SELECT
						ga.allocation_id as allocation_id,
						ga.employee_id as employee_id,
						ga.active_employee as active_employee,
						ga.number_of_days as number_of_days,
						ga.number_of_hours as number_of_hours,
						ga.department_id as department_id,
						ga.work_entry_type_id as work_entry_type_id,
						ga.state as state,
						ga.date_from as date_from,
						ga.date_to as date_to,
						ga.company_id as company_id,
                        ga.allows_negative as allows_negative,
                        ga.unit_of_measure as unit_of_measure,
						ga.overlap_group as overlap_group,
                        LEAD(ga.allocation_id) OVER (
                            PARTITION BY ga.employee_id, ga.work_entry_type_id, ga.overlap_group
                            ORDER BY ga.date_from, ga.allocation_id
                        ) IS NULL as is_last,
						ROW_NUMBER() OVER (
							PARTITION BY ga.employee_id, ga.work_entry_type_id, ga.overlap_group
							ORDER BY ga.date_from, ga.allocation_id
						) as fifo_rank,
						SUM(ga.number_of_days) OVER (
							PARTITION BY ga.employee_id, ga.work_entry_type_id, ga.overlap_group
							ORDER BY ga.date_from, ga.allocation_id
							ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
						) as cumulative_allocated_days,
						SUM(ga.number_of_hours) OVER (
							PARTITION BY ga.employee_id, ga.work_entry_type_id, ga.overlap_group
							ORDER BY ga.date_from, ga.allocation_id
							ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
						) as cumulative_allocated_hours
                    FROM grouped_allocations ga
                ),
>>>>>>> 5af724cad35ebe8d4a04ea0de590ef1ea407941f

<<<<<<< 09e482c7a38027dcf11d2b065427952075871221
        report_records = []
        row_id = 1
        for employee in employees:
            scoped_type_ids = relevant_types_by_employee.get(employee.id, set())
            for work_entry_type in work_entry_types:
                if work_entry_type.id not in scoped_type_ids:
                    continue
                allocated_days, allocated_hours, left_days, left_hours = self._get_report_duration(
                    work_entry_type, allocations_leaves_consumed[employee][work_entry_type],
                    to_recheck[employee][work_entry_type], target_date,
||||||| 98e979869aeda0269bb6837f868ce9965bdc3d19
                /* Identify the EARLIEST valid allocation for each leave */
                leave_entry_points as (
                    SELECT
                        vl.leave_id,
                        vl.number_of_days,
                        vl.number_of_hours,
                        vl.employee_id,
                        vl.work_entry_type_id,
                        oa.overlap_group,
                        MIN(oa.fifo_rank) as entry_rank
                    FROM validated_leaves vl
                    JOIN ordered_allocations oa
                        ON  vl.employee_id = oa.employee_id
                        AND vl.work_entry_type_id = oa.work_entry_type_id
                        AND vl.date_from::date <= COALESCE(oa.date_to, 'infinity')
                        AND vl.date_to::date >= oa.date_from
                    GROUP BY vl.leave_id, vl.number_of_days, vl.number_of_hours,
                             vl.employee_id, vl.work_entry_type_id, oa.overlap_group
                ),

                /* Aggregate entry points by rank for cumulative summing */
                taken_by_rank as (
                    SELECT
                        employee_id,
                        work_entry_type_id,
                        overlap_group,
                        entry_rank,
                        SUM(number_of_days) as rank_days,
                        SUM(number_of_hours) as rank_hours
                    FROM leave_entry_points
                    GROUP BY employee_id, work_entry_type_id, overlap_group, entry_rank
                ),

                /* FIFO remaining balance per allocation */
                fifo_balances as (
                    SELECT
                        sub.employee_id,
                        sub.active_employee,
                        CASE
                            WHEN sub.allows_negative
                                THEN sub.cumul_rem_days - COALESCE(LAG(sub.cumul_rem_days) OVER w, 0)
                            ELSE GREATEST(sub.cumul_rem_days - COALESCE(LAG(sub.cumul_rem_days) OVER w, 0), 0)
                        END as number_of_days,
                        CASE
                            WHEN sub.allows_negative
                                THEN sub.cumul_rem_hours - COALESCE(LAG(sub.cumul_rem_hours) OVER w, 0)
                            ELSE GREATEST(sub.cumul_rem_hours - COALESCE(LAG(sub.cumul_rem_hours) OVER w, 0), 0)
                        END as number_of_hours,
                        sub.department_id,
                        sub.work_entry_type_id,
                        sub.state,
                        sub.date_from,
                        sub.date_to,
                        sub.company_id
                    FROM (
                        SELECT
                            oa.*,
                            CASE
                                WHEN oa.allows_negative AND oa.is_last
                                    THEN oa.cumulative_allocated_days - SUM(COALESCE(tbr.rank_days, 0)) OVER w
                                ELSE GREATEST(oa.cumulative_allocated_days - SUM(COALESCE(tbr.rank_days, 0)) OVER w, 0)
                            END as cumul_rem_days,
                            CASE
                                WHEN oa.allows_negative AND oa.is_last
                                    THEN oa.cumulative_allocated_hours - SUM(COALESCE(tbr.rank_hours, 0)) OVER w
                                ELSE GREATEST(oa.cumulative_allocated_hours - SUM(COALESCE(tbr.rank_hours, 0)) OVER w, 0)
                            END as cumul_rem_hours
                        FROM ordered_allocations oa
                        LEFT JOIN taken_by_rank tbr
                            ON  tbr.employee_id = oa.employee_id
                            AND tbr.work_entry_type_id = oa.work_entry_type_id
                            AND tbr.overlap_group = oa.overlap_group
                            AND tbr.entry_rank = oa.fifo_rank
                        WINDOW w AS (PARTITION BY oa.employee_id, oa.work_entry_type_id, oa.overlap_group ORDER BY oa.fifo_rank)
                    ) sub
                    WINDOW w AS (PARTITION BY sub.employee_id, sub.work_entry_type_id, sub.overlap_group ORDER BY sub.fifo_rank)
=======
                /* Identify the EARLIEST valid allocation for each leave */
                leave_entry_points as (
                    SELECT
                        vl.leave_id,
                        vl.number_of_days,
                        vl.number_of_hours,
                        vl.employee_id,
                        vl.work_entry_type_id,
                        oa.overlap_group,
                        MIN(oa.fifo_rank) as entry_rank
                    FROM validated_leaves vl
                    JOIN ordered_allocations oa
                        ON  vl.employee_id = oa.employee_id
                        AND vl.work_entry_type_id = oa.work_entry_type_id
                        AND vl.date_from::date <= COALESCE(oa.date_to, 'infinity')
                        AND vl.date_to::date >= oa.date_from
                    GROUP BY vl.leave_id, vl.number_of_days, vl.number_of_hours,
                             vl.employee_id, vl.work_entry_type_id, oa.overlap_group
                ),

                /* Aggregate entry points by rank for cumulative summing */
                taken_by_rank as (
                    SELECT
                        employee_id,
                        work_entry_type_id,
                        overlap_group,
                        entry_rank,
                        SUM(number_of_days) as rank_days,
                        SUM(number_of_hours) as rank_hours
                    FROM leave_entry_points
                    GROUP BY employee_id, work_entry_type_id, overlap_group, entry_rank
                ),

                /* FIFO remaining balance per allocation */
                fifo_balances as (
                    SELECT
                        sub.employee_id,
                        sub.active_employee,
                        CASE
                            WHEN sub.allows_negative
                                THEN sub.cumul_rem_days - COALESCE(LAG(sub.cumul_rem_days) OVER w, 0)
                            ELSE GREATEST(sub.cumul_rem_days - COALESCE(LAG(sub.cumul_rem_days) OVER w, 0), 0)
                        END as number_of_days,
                        CASE
                            WHEN sub.allows_negative
                                THEN sub.cumul_rem_hours - COALESCE(LAG(sub.cumul_rem_hours) OVER w, 0)
                            ELSE GREATEST(sub.cumul_rem_hours - COALESCE(LAG(sub.cumul_rem_hours) OVER w, 0), 0)
                        END as number_of_hours,
                        sub.number_of_days / NULLIF(sub.number_of_hours, 0) as days_per_hour,
                        sub.unit_of_measure,
                        sub.department_id,
                        sub.work_entry_type_id,
                        sub.state,
                        sub.date_from,
                        sub.date_to,
                        sub.company_id
                    FROM (
                        SELECT
                            oa.*,
                            CASE
                                WHEN oa.allows_negative AND oa.is_last
                                    THEN oa.cumulative_allocated_days - SUM(COALESCE(tbr.rank_days, 0)) OVER w
                                ELSE GREATEST(oa.cumulative_allocated_days - SUM(COALESCE(tbr.rank_days, 0)) OVER w, 0)
                            END as cumul_rem_days,
                            CASE
                                WHEN oa.allows_negative AND oa.is_last
                                    THEN oa.cumulative_allocated_hours - SUM(COALESCE(tbr.rank_hours, 0)) OVER w
                                ELSE GREATEST(oa.cumulative_allocated_hours - SUM(COALESCE(tbr.rank_hours, 0)) OVER w, 0)
                            END as cumul_rem_hours
                        FROM ordered_allocations oa
                        LEFT JOIN taken_by_rank tbr
                            ON  tbr.employee_id = oa.employee_id
                            AND tbr.work_entry_type_id = oa.work_entry_type_id
                            AND tbr.overlap_group = oa.overlap_group
                            AND tbr.entry_rank = oa.fifo_rank
                        WINDOW w AS (PARTITION BY oa.employee_id, oa.work_entry_type_id, oa.overlap_group ORDER BY oa.fifo_rank)
                    ) sub
                    WINDOW w AS (PARTITION BY sub.employee_id, sub.work_entry_type_id, sub.overlap_group ORDER BY sub.fifo_rank)
>>>>>>> 5af724cad35ebe8d4a04ea0de590ef1ea407941f
                )
                primary_allocated, primary_left = (
                    (allocated_hours, left_hours) if work_entry_type.unit_of_measure == 'hour'
                    else (allocated_days, left_days)
                )
                if not primary_allocated and not primary_left:
                    continue
                common_values = {
                    'employee_id': employee.id,
                    'active_employee': employee.active,
                    'department_id': employee.department_id.id or None,
                    'work_entry_type_id': work_entry_type.id,
                    'company_id': employee.company_id.id or None,
                }
                report_records.append({
                    'id': row_id, **common_values,
                    'number_of_days': allocated_days, 'number_of_hours': allocated_hours,
                    'holiday_status': 'allocated',
                })
                row_id += 1
                report_records.append({
                    'id': row_id, **common_values,
                    'number_of_days': left_days, 'number_of_hours': left_hours,
                    'holiday_status': 'left',
                })
                row_id += 1
        return report_records

    def _get_report_scope(self, target_date):
        self.env.flush_all()
        query = """
            SELECT DISTINCT allocation.work_entry_type_id, allocation.employee_id
              FROM hr_leave_allocation allocation
             WHERE allocation.state = 'validate'
               AND allocation.employee_company_id IN %s
               AND allocation.date_from <= %s
               AND (allocation.date_to IS NULL OR allocation.date_to >= %s)
        """
        params = [tuple(self.env.companies.ids), target_date, target_date]
        if self.env.context.get('active_model') == 'hr.employee' and self.env.context.get('active_ids'):
            query += " AND allocation.employee_id IN %s"
            params.append(tuple(self.env.context['active_ids']))
        self.env.cr.execute(query, params)
        employees_by_work_entry_type = defaultdict(list)
        for work_entry_type_id, employee_id in self.env.cr.fetchall():
            employees_by_work_entry_type[work_entry_type_id].append(employee_id)
        return employees_by_work_entry_type

    def _get_report_duration(self, work_entry_type, allocations_data, extra_data, target_date):
        primary_unit = 'hours' if work_entry_type.unit_of_measure == 'hour' else 'days'
        secondary_unit = 'days' if primary_unit == 'hours' else 'hours'
        allocated = {'days': 0.0, 'hours': 0.0}
        left = {'days': 0.0, 'hours': 0.0}
        for allocation, data in allocations_data.items():
            if not allocation:
                continue
            if allocation.date_from > target_date or (allocation.date_to and allocation.date_to < target_date):
                continue
            allocated['days'] += allocation.number_of_days
            allocated['hours'] += allocation.number_of_hours
            left[primary_unit] += data[f'{primary_unit}_virtual_remaining_leaves']
            left[secondary_unit] += data[f'{secondary_unit}_remaining']
        if work_entry_type.allows_negative:
            left[primary_unit] -= sum(excess['amount'] for excess in extra_data['excess_days'].values())
        return allocated['days'], allocated['hours'], left['days'], left['hours']

    def _generate_report_query(self, report_records):
        if not report_records:
            return SQL("""(
                SELECT
<<<<<<< 09e482c7a38027dcf11d2b065427952075871221
                NULL::INTEGER AS id,
                    NULL::INTEGER AS employee_id,
                    NULL::BOOLEAN AS active_employee,
                    NULL::REAL AS number_of_days,
                    NULL::REAL AS number_of_hours,
                    NULL::INTEGER AS department_id,
                    NULL::INTEGER AS work_entry_type_id,
                    NULL::VARCHAR AS holiday_status,
                    NULL::INTEGER AS company_id
                WHERE FALSE
            )""")
        column_names = list(report_records[0].keys())
        report_records_tuples = [
            tuple(report_record[column_name] for column_name in column_names)
            for report_record in report_records
        ]
        select_columns = SQL(', ').join(
            SQL("%s::int4 AS %s", SQL.identifier(name), SQL.identifier(name)) if name == 'department_id'
            else SQL.identifier(name)
            for name in column_names
        )
        return SQL(
            """(
                WITH report_records (%(columns)s) AS (
                    VALUES %(values)s
                )
                SELECT %(select_columns)s FROM report_records
            )""",
            columns=SQL(', ').join(map(SQL.identifier, column_names)),
            values=SQL(', ').join(report_records_tuples),
            select_columns=select_columns,
        )
||||||| 98e979869aeda0269bb6837f868ce9965bdc3d19
                    row_number() OVER (ORDER BY leaves.employee_id, leaves.date_from) as id,
					leaves.employee_id as employee_id,
					leaves.active_employee as active_employee,
					leaves.number_of_days as number_of_days,
					leaves.number_of_hours as number_of_hours,
					leaves.department_id as department_id,
					leaves.work_entry_type_id as work_entry_type_id,
					leaves.state as state,
					leaves.date_from as date_from,
					leaves.date_to as date_to,
					leaves.holiday_status as holiday_status,
					leaves.company_id as company_id
                FROM (
                    /* Remaining leave balances */
                    SELECT
						fb.employee_id as employee_id,
						fb.active_employee as active_employee,
						fb.number_of_days as number_of_days,
						fb.number_of_hours as number_of_hours,
						fb.department_id as department_id,
						fb.work_entry_type_id as work_entry_type_id,
						fb.state as state,
						fb.date_from::timestamp + interval '12 hours' as date_from,
						fb.date_to::timestamp + interval '12 hours' as date_to,
						'left' as holiday_status,
						fb.company_id as company_id
                    FROM fifo_balances fb

                    /* Planned and taken leave requests */
                    UNION ALL SELECT
						request.employee_id as employee_id,
						employee.active as active_employee,
						request.number_of_days as number_of_days,
						request.number_of_hours as number_of_hours,
						v.department_id as department_id,
						request.work_entry_type_id as work_entry_type_id,
						request.state as state,
						request.date_from as date_from,
						request.date_to as date_to,
						CASE
							WHEN request.state IN ('validate', 'validate1') THEN 'taken'
							WHEN request.state = 'confirm' THEN 'planned'
						END as holiday_status,
						request.employee_company_id as company_id
                    FROM hr_leave as request
                    JOIN hr_employee as employee ON (request.employee_id = employee.id)
                    LEFT JOIN hr_version v ON v.id = employee.current_version_id
                    WHERE request.state IN ('confirm', 'validate', 'validate1') AND request.time_rule_id IS NULL
                ) leaves
            );
        """)
=======
                    row_number() OVER (ORDER BY leaves.employee_id, leaves.date_from) as id,
					leaves.employee_id as employee_id,
					leaves.active_employee as active_employee,
					leaves.number_of_days as number_of_days,
					leaves.number_of_hours as number_of_hours,
					leaves.department_id as department_id,
					leaves.work_entry_type_id as work_entry_type_id,
					leaves.state as state,
					leaves.date_from as date_from,
					leaves.date_to as date_to,
					leaves.holiday_status as holiday_status,
					leaves.company_id as company_id
                FROM (
                    /* Remaining leave balances */
                    SELECT
						fb.employee_id as employee_id,
						fb.active_employee as active_employee,
                        CASE WHEN fb.unit_of_measure = 'hour' THEN
                            COALESCE(fb.number_of_hours * fb.days_per_hour, 0)
                        ELSE fb.number_of_days END as number_of_days,
						fb.number_of_hours as number_of_hours,
						fb.department_id as department_id,
						fb.work_entry_type_id as work_entry_type_id,
						fb.state as state,
						fb.date_from::timestamp + interval '12 hours' as date_from,
						fb.date_to::timestamp + interval '12 hours' as date_to,
						'left' as holiday_status,
						fb.company_id as company_id
                    FROM fifo_balances fb

                    /* Planned and taken leave requests */
                    UNION ALL SELECT
						request.employee_id as employee_id,
						employee.active as active_employee,
						request.number_of_days as number_of_days,
						request.number_of_hours as number_of_hours,
						v.department_id as department_id,
						request.work_entry_type_id as work_entry_type_id,
						request.state as state,
						request.date_from as date_from,
						request.date_to as date_to,
						CASE
							WHEN request.state IN ('validate', 'validate1') THEN 'taken'
							WHEN request.state = 'confirm' THEN 'planned'
						END as holiday_status,
						request.employee_company_id as company_id
                    FROM hr_leave as request
                    JOIN hr_employee as employee ON (request.employee_id = employee.id)
                    LEFT JOIN hr_version v ON v.id = employee.current_version_id
                    WHERE request.state IN ('confirm', 'validate', 'validate1') AND request.time_rule_id IS NULL
                ) leaves
            );
        """)
>>>>>>> 5af724cad35ebe8d4a04ea0de590ef1ea407941f

    @api.model
    def action_time_off_analysis(self):
        domain = [('company_id', 'in', self.env.companies.ids)]
        if self.env.context.get('active_ids'):
            domain = [('employee_id', 'in', self.env.context.get('active_ids', []))]

        return {
            'name': self.env._('Balance'),
            'type': 'ir.actions.act_window',
            'res_model': 'hr.leave.employee.type.report',
            'view_mode': 'pivot',
            'search_view_id': [self.env.ref('hr_holidays.view_search_hr_holidays_employee_type_report').id],
            'domain': domain,
            'help': self.env._("""
                <p class="o_view_nocontent_empty_folder">
                    No Balance yet!
                </p>
                <p>
                    Why don't you start by <a type="action" class="text-link" name="%d">Allocating Time off</a> ?
                </p>
            """, self.env.ref("hr_holidays.hr_leave_allocation_action_form").id),
            'context': {
                'search_default_left_balance': True,
                'search_default_company': True,
                'search_default_employee': True,
                'group_expand': True,
            },
        }
