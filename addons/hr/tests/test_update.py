# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import patch

from odoo.tools import SQL

from odoo.addons.base.tests.common import BaseCommon
from odoo.addons.mail.tests.common import mail_new_test_user


class TestUpdateEmployeesCommon(BaseCommon):
    # Executed from a cron no need to test access right
    _test_user_groups = None

    def _count(self):
        return self.env['publisher_warranty.contract']._get_message()['nbr_employees_wo_user']


