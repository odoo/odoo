# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import tagged, TransactionCase


class TestHrAttendanceScenario(TransactionCase):
    def test_load_scenario(self):
        """Loading the attendance demo scenario runs without error."""
        self.env['hr.attendance']._load_demo_data()
