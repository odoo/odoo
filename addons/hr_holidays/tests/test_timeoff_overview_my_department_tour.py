from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.tests import tagged

from odoo.addons.base.tests.common import HttpCaseWithUserDemo


@tagged("post_install", "-at_install")
class TestTimeOffOverviewMyDepartmentTour(HttpCaseWithUserDemo):

    def test_time_off_overview_my_department_tour(self):
        self.user_demo.company_id.country_id = self.env.ref("base.us")
        self.user_demo.group_ids |= self.env.ref("hr_holidays.group_hr_holidays_employee")

        if not self.user_demo.employee_id:
            self.env["hr.employee"].create(
                {
                    "name": "Demo Employee",
                    "user_id": self.user_demo.id,
                },
            )

        leave_type = self.env["hr.work.entry.type"].create(
            {
                "name": "Test Leave Type",
                "code": "TEST_LEAVE",
                "requires_allocation": False,
                "country_id": self.user_demo.company_id.country_id.id,
            },
        )

        date_from = fields.Date.today() + relativedelta(years=1, weekday=0)
        self.env["hr.leave"].create(
            {
                "name": "Test Leave",
                "employee_id": self.user_demo.employee_id.id,
                "work_entry_type_id": leave_type.id,
                "request_date_from": date_from,
                "request_date_to": date_from + relativedelta(days=2),
            },
        )

        self.start_tour("/odoo", "time_off_overview_my_department_tour", login=self.user_demo.login)
