# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models, tools, _


class HrLeaveEmployeeTypeReport(models.Model):
    _name = 'hr.leave.employee.type.report'
    _description = 'Time Off Summary / Report'
    _auto = False
    _order = "date_from DESC, employee_id"

    employee_id = fields.Many2one('hr.employee', string="Employee", readonly=True)
    active_employee = fields.Boolean(readonly=True)
    number_of_days = fields.Float('Number of Days', readonly=True, aggregator="sum")
    number_of_hours = fields.Float('Number of Hours', readonly=True, aggregator="sum")
    department_id = fields.Many2one('hr.department', string='Department', readonly=True)
    work_entry_type_id = fields.Many2one("hr.work.entry.type", string="Time Type", readonly=True)
    holiday_status = fields.Selection([
        ('taken', 'Taken'), #taken = validated
        ('left', 'Left'),
        ('planned', 'Planned')
    ])
    state = fields.Selection([
        ('cancel', 'Cancelled'),
        ('confirm', 'To Approve'),
        ('refuse', 'Refused'),
        ('validate1', 'Second Approval'),
        ('validate', 'Approved')
        ], string='Status', readonly=True)
    date_from = fields.Datetime('Start Date', readonly=True)
    date_to = fields.Datetime('End Date', readonly=True)
    company_id = fields.Many2one('res.company', string="Company", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, 'hr_leave_employee_type_report')

        self.env.cr.execute("""
            CREATE or REPLACE view hr_leave_employee_type_report as (
                WITH
                /* Validated leaves */
                validated_leaves as (
                    SELECT
						l.id as leave_id,
						l.employee_id as employee_id,
						l.number_of_days as number_of_days,
						l.number_of_hours as number_of_hours,
						l.work_entry_type_id as work_entry_type_id,
						l.date_from as date_from,
						l.date_to as date_to
                    FROM hr_leave l
                    WHERE l.state IN ('validate', 'validate1')
                ),

                /* Base allocations with overlap group detection */
                base_allocations as (
                    SELECT
						allocation.id as allocation_id,
						allocation.employee_id as employee_id,
						employee.active as active_employee,
						allocation.number_of_days as number_of_days,
						allocation.number_of_hours_display as number_of_hours,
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

                /* Assign overlap group ids */
                grouped_allocations as (
                    SELECT
						ba.*,
						SUM(ba.is_new_group) OVER (
							PARTITION BY ba.employee_id, ba.work_entry_type_id
							ORDER BY ba.date_from, ba.allocation_id
							ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
						) as overlap_group
                    FROM base_allocations ba
                ),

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
<<<<<<< 0e33d604511b17023409123f8ba4ac6a9ac33235
                        GREATEST(sub.cumul_rem_days - COALESCE(LAG(sub.cumul_rem_days) OVER w, 0), 0) as number_of_days,
                        GREATEST(sub.cumul_rem_hours - COALESCE(LAG(sub.cumul_rem_hours) OVER w, 0), 0) as number_of_hours,
||||||| a967749d76b83054999db5d8145fec19e148e30a
                        GREATEST(sub.cumul_rem_days - COALESCE(LAG(sub.cumul_rem_days) OVER w, 0), 0) as number_of_days,
                        GREATEST(sub.cumul_rem_hours - COALESCE(LAG(sub.cumul_rem_hours) OVER w, 0), 0) as number_of_hours,
                        sub.number_of_days / NULLIF(sub.number_of_hours, 0) as days_per_hour,
=======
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
>>>>>>> 5e618c95a6dfb32331453d4c4e159c568c24bf2b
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
                )

                /* Final unified result */
                SELECT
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
<<<<<<< 0e33d604511b17023409123f8ba4ac6a9ac33235
                    WHERE fb.number_of_days >= 0
||||||| a967749d76b83054999db5d8145fec19e148e30a
                    JOIN hr_work_entry_type lt ON lt.id = fb.work_entry_type_id
                    WHERE fb.number_of_days >= 0
=======
                    JOIN hr_work_entry_type lt ON lt.id = fb.work_entry_type_id
>>>>>>> 5e618c95a6dfb32331453d4c4e159c568c24bf2b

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
                    WHERE request.state IN ('confirm', 'validate', 'validate1')
                ) leaves
            );
        """)

    @api.model
    def action_time_off_analysis(self):
        domain = [('company_id', 'in', self.env.companies.ids)]
        if self.env.context.get('active_ids'):
            domain = [('employee_id', 'in', self.env.context.get('active_ids', [])),
                      ('state', '!=', 'cancel')]

        return {
            'name': _('Balance'),
            'type': 'ir.actions.act_window',
            'res_model': 'hr.leave.employee.type.report',
            'view_mode': 'pivot',
            'search_view_id': [self.env.ref('hr_holidays.view_search_hr_holidays_employee_type_report').id],
            'domain': domain,
            'help': _("""
                <p class="o_view_nocontent_empty_folder">
                    No Balance yet!
                </p>
                <p>
                    Why don't you start by <a type="action" class="text-link" name="%d">Allocating Time off</a> ?
                </p>
            """, self.env.ref("hr_holidays.hr_leave_allocation_action_form").id),
            'context': {
                'search_default_year': True,
                'search_default_company': True,
                'search_default_employee': True,
                'group_expand': True,
            }
        }
