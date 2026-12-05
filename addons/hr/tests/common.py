# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import common


# Mail (tracking, creation log, followers) is not what most HR tests check, while it makes up a good part
# of their cost: the HR test commons disable it, the tests checking it enable it back.
DISABLED_MAIL_CONTEXT = {
    'tracking_disable': True,
    'mail_notrack': True,
    'mail_create_nolog': True,
    'mail_create_nosubscribe': True,
}
ENABLED_MAIL_CONTEXT = dict.fromkeys(DISABLED_MAIL_CONTEXT, False)


class TestHrCommon(common.TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, **DISABLED_MAIL_CONTEXT))

        cls.env.company.resource_calendar_id = cls.env['resource.calendar'].create({
            'attendance_ids': [
                (0, 0,
                    {
                        'dayofweek': weekday,
                        'hour_from': hour,
                        'hour_to': hour + 4,
                    })
                for weekday in ['0', '1', '2', '3', '4']
                for hour in [8, 13]
            ],
            'name': 'Standard 40h/week',
        })

        cls.res_users_hr_officer = mail_new_test_user(
            cls.env,
            email='hro@example.com',
            login='hro',
            groups='base.group_user,hr.group_hr_user,base.group_partner_manager',
            name='HR Officer',
        )

        cls.res_users_hr_manager = mail_new_test_user(
            cls.env,
            email='manager@example.com',
            login='manager',
            groups='base.group_user,hr.group_hr_manager,base.group_partner_manager',
            name='HR Admin',
        )

        cls.work_location = cls.env['hr.work.location'].create({
            'name': "Office 1",
            'location_type': "office",
            'address_id': cls.env.company.partner_id.id,
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Richard',
            'sex': 'male',
            'country_id': cls.env.ref('base.be').id,
            'work_location_id': cls.work_location.id,
        })
