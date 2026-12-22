from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.tests import tagged

from odoo.addons.base.tests.common import TransactionCaseWithUserDemo


@tagged("post_install", "-at_install")
class TestTimeOffOverviewMyDepartmentTour(TransactionCaseWithUserDemo):

    def test_time_off_overview_my_department_tour(self):
        """An employee reads the overview filtered on My Department with all calendar fields without access error."""
        self.user_demo.company_id.country_id = self.env.ref("base.us")
        self.user_demo.group_ids |= self.env.ref("hr_holidays.group_hr_holidays_employee")

        if not self.user_demo.employee_id:
            self.env["hr.employee"].create(
                {
                    "name": "Demo Employee",
                    "user_id": self.user_demo.id,
                },
            )
        self.user_demo.employee_id.department_id = self.env["hr.department"].create({"name": "Demo Department"})

        leave_type = self.env["hr.work.entry.type"].create(
            {
                "name": "Test Leave Type",
                "code": "TEST_LEAVE",
                "requires_allocation": False,
                "country_id": self.user_demo.company_id.country_id.id,
            },
        )

        date_from = fields.Date.today() + relativedelta(years=1, weekday=0)
        leave = self.env["hr.leave"].create(
            {
                "name": "Test Leave",
                "employee_id": self.user_demo.employee_id.id,
                "work_entry_type_id": leave_type.id,
                "request_date_from": date_from,
                "request_date_to": date_from + relativedelta(days=2),
            },
        )

        # the overview filtered on "My Department", read with every field of its calendar view: no access error
        calendar_reports = self.env["hr.leave.report.calendar"].with_user(self.user_demo)
        views = calendar_reports.get_views([(False, "calendar"), (False, "search")])
        self.assertIn("member_of_department", views["views"]["search"]["arch"])
        specification = {field_name: {} for field_name in views["models"]["hr.leave.report.calendar"]["fields"]}
        records = calendar_reports.web_search_read([("member_of_department", "=", True)], specification)["records"]
        self.assertIn(leave.id, [record["id"] for record in records])
