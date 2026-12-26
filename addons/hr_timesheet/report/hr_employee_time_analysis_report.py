# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.tools.sql import drop_view_if_exists, SQL


class HrEmployeeTimeAnalysisReport(models.Model):
    _name = 'hr.employee.time.analysis.report'
    _description = "Employee Time Analysis Report"
    _auto = False
    _order = 'date desc'
    _depends = {
        'account.analytic.line': ['employee_id', 'company_id', 'date', 'unit_amount', 'project_id'],
        'hr.employee': ['current_version_id'],
        'hr.version': ['department_id', 'parent_id'],
    }

    employee_id = fields.Many2one('hr.employee', string="Employee", readonly=True)
    department_id = fields.Many2one('hr.department', string="Department", readonly=True)
    manager_id = fields.Many2one('hr.employee', string="Manager", readonly=True)
    company_id = fields.Many2one('res.company', string="Company", readonly=True)
    date = fields.Date(string="Date", readonly=True)
    actual_time = fields.Float(string="Actual Time", readonly=True)

    @api.model
    def _select(self):
        return SQL("""
            SELECT MIN(A.id) AS id,
                   A.employee_id AS employee_id,
                   V.department_id AS department_id,
                   V.parent_id AS manager_id,
                   A.company_id AS company_id,
                   A.date AS date,
                   SUM(A.unit_amount) AS actual_time
        """)

    @api.model
    def _from(self):
        return SQL("""
            FROM account_analytic_line A
            JOIN hr_employee E ON E.id = A.employee_id
            LEFT JOIN hr_version V ON V.id = E.current_version_id
        """)

    @api.model
    def _where(self):
        return SQL("""
            WHERE A.project_id IS NOT NULL
              AND A.employee_id IS NOT NULL
        """)

    @api.model
    def _group_by(self):
        return SQL("GROUP BY A.employee_id, A.company_id, V.department_id, V.parent_id, A.date")

    @api.model
    def _query(self):
        return SQL("%s %s %s %s", self._select(), self._from(), self._where(), self._group_by())

    def init(self):
        drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(SQL(
            "CREATE OR REPLACE VIEW %s AS (%s)",
            SQL.identifier(self._table),
            self._query(),
        ))
