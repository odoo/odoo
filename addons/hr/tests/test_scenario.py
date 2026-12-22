# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import tagged, TransactionCase


class TestHrScenario(TransactionCase):

    def test_load_scenario(self):
        """The HR demo scenario loads without error."""
        self.env['hr.employee']._load_scenario()
