# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.addons.mail.tests.common import MailCase, mail_new_test_user
from odoo.tests import common

_SETUP_NO_MAIL_CONTEXT = {
    'mail_create_nolog': True,
    'mail_create_nosubscribe': True,
    'mail_notrack': True,
    'tracking_disable': True,
}


class TestHrCommon(common.TransactionCase):
    _keep_mail_tracking = False

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not cls._keep_mail_tracking and not issubclass(cls, MailCase):
            cls.env = cls.env(context=dict(cls.env.context, **_SETUP_NO_MAIL_CONTEXT))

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

        group_user = cls.env.ref('base.group_user').id
        group_partner_mgr = cls.env.ref('base.group_partner_manager').id
        group_hr_user = cls.env.ref('hr.group_hr_user').id
        group_hr_mgr = cls.env.ref('hr.group_hr_manager').id
        cls.res_users_hr_officer, cls.res_users_hr_manager = cls.env['res.users'].sudo().with_context(
            mail_create_nolog=True,
            mail_create_nosubscribe=True,
            mail_notrack=True,
            no_reset_password=True,
        ).create([
            {
                'name': 'HR Officer',
                'login': 'hro',
                'password': 'hroxxxxx',
                'email': 'hro@example.com',
                'group_ids': [Command.set([group_user, group_hr_user, group_partner_mgr])],
            },
            {
                'name': 'HR Admin',
                'login': 'manager',
                'password': 'managerx',
                'email': 'manager@example.com',
                'group_ids': [Command.set([group_user, group_hr_mgr, group_partner_mgr])],
            },
        ])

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
