# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Time Off',
    'version': '1.6',
    'category': 'Human Resources/Time Off',
    'sequence': 85,
    'summary': 'Allocate time off and follow leave requests',
    'website': 'https://www.odoo.com/app/time-off',
    'description': """
Manage time off requests and allocations
========================================

This application controls the time off schedule of your company. It allows employees to request time off. Then, managers can review requests for time off and approve or reject them. This way you can control the overall time off planning for the company or department.

You can configure several kinds of time off (sickness, paid days, ...) and allocate time off to an employee or department quickly using time off allocation. An employee can also make a request for more days off by making a new time off allocation. It will increase the total of available days for that time type (if the request is accepted).

You can keep track of time off in different ways by following reports:

* Time Off Summary
* Time Off by Department
* Time Off Analysis

A synchronization with an internal agenda (Meetings of the CRM module) is also possible in order to automatically create a meeting when a time off request is accepted by setting up a type of meeting in the time type.
""",
    'depends': ['hr_work_entry', 'hr_calendar', 'resource'],
    'data': [
        'data/hr_time_rule_data.xml',
        'data/report_paperformat.xml',
        'data/mail_activity_type_data.xml',
        'data/mail_message_subtype_data.xml',
        'data/hr_work_entry_type_data.xml',
        'data/ir_cron_data.xml',
        'data/hr_holidays_tour.xml',
        'data/mail_template_data.xml',

        'security/hr_holidays_security.xml',

        'wizard/hr_holidays_cancel_leave_views.xml',
        'wizard/hr_holidays_summary_employees_views.xml',
        'wizard/hr_leave_generate_multi_wizard_views.xml',
        'wizard/hr_leave_allocation_generate_multi_wizard_views.xml',
        'wizard/load_public_holiday_wizard_views.xml',

        'views/resource_views.xml',
        'views/hr_leave_views.xml',
        'views/hr_work_entry_type_views.xml',
        'views/hr_leave_allocation_views.xml',
        'views/hr_leave_accrual_views.xml',
        'views/hr_leave_mandatory_day_views.xml',
        'views/mail_activity_views.xml',
        'views/calendar_views.xml',

        'report/hr_holidays_templates.xml',
        'report/hr_holidays_reports.xml',
        'report/hr_leave_reports.xml',
        'report/hr_leave_report_calendar.xml',
        'report/hr_leave_employee_type_report.xml',
        'report/hr_leave_employee_report_views.xml',

        'views/hr_views.xml',
        'views/hr_holidays_views.xml',
        'views/hr_time_rule_views.xml',
        'security/ir.access.csv',
    ],
    'other_files': [
        'data/public_holidays/public_holidays_ar.csv',
        'data/public_holidays/public_holidays_au.csv',
        'data/public_holidays/public_holidays_be.csv',
        'data/public_holidays/public_holidays_br.csv',
        'data/public_holidays/public_holidays_ca.csv',
        'data/public_holidays/public_holidays_ch.csv',
        'data/public_holidays/public_holidays_cl.csv',
        'data/public_holidays/public_holidays_cn.csv',
        'data/public_holidays/public_holidays_co.csv',
        'data/public_holidays/public_holidays_de.csv',
        'data/public_holidays/public_holidays_do.csv',
        'data/public_holidays/public_holidays_dz.csv',
        'data/public_holidays/public_holidays_ec.csv',
        'data/public_holidays/public_holidays_eg.csv',
        'data/public_holidays/public_holidays_es.csv',
        'data/public_holidays/public_holidays_fi.csv',
        'data/public_holidays/public_holidays_fr.csv',
        'data/public_holidays/public_holidays_gb.csv',
        'data/public_holidays/public_holidays_gt.csv',
        'data/public_holidays/public_holidays_hk.csv',
        'data/public_holidays/public_holidays_ie.csv',
        'data/public_holidays/public_holidays_in.csv',
        'data/public_holidays/public_holidays_it.csv',
        'data/public_holidays/public_holidays_jo.csv',
        'data/public_holidays/public_holidays_jp.csv',
        'data/public_holidays/public_holidays_ke.csv',
        'data/public_holidays/public_holidays_lt.csv',
        'data/public_holidays/public_holidays_lu.csv',
        'data/public_holidays/public_holidays_ma.csv',
        'data/public_holidays/public_holidays_mx.csv',
        'data/public_holidays/public_holidays_my.csv',
        'data/public_holidays/public_holidays_nl.csv',
        'data/public_holidays/public_holidays_pa.csv',
        'data/public_holidays/public_holidays_pe.csv',
        'data/public_holidays/public_holidays_ph.csv',
        'data/public_holidays/public_holidays_pl.csv',
        'data/public_holidays/public_holidays_ro.csv',
        'data/public_holidays/public_holidays_sa.csv',
        'data/public_holidays/public_holidays_sg.csv',
        'data/public_holidays/public_holidays_sk.csv',
        'data/public_holidays/public_holidays_th.csv',
        'data/public_holidays/public_holidays_tr.csv',
        'data/public_holidays/public_holidays_us.csv',
        'data/public_holidays/public_holidays_uy.csv',
        'data/public_holidays/public_holidays_ve.csv',
        'data/public_holidays/public_holidays_vn.csv',
        'data/public_holidays/public_holidays_za.csv',
    ],
    'demo': [
        'data/hr_holidays_demo.xml',
    ],
    'test_data': [
        'tests/data/hr_holidays_test_data.xml',
    ],
    'application': True,
    'assets': {
        'web.assets_backend': [
            "hr_holidays/static/src/core/common/**/*",
            "hr_holidays/static/src/core/web/**/*",
            'hr_holidays/static/src/**/*',
            ('remove', 'hr_holidays/static/src/views/graph/**'),
            # Don't include dark mode files in light mode
            ('remove', 'hr_holidays/static/src/**/*.dark.css'),
        ],
        'web.assets_backend_lazy': [
            'hr_holidays/static/src/views/graph/**',
        ],
        "web.assets_web_dark": [
            'hr_holidays/static/src/**/*.dark.css',
        ],
        'im_livechat.assets_embed_core': [
            'hr_holidays/static/src/core/common/**/*',
        ],
        'im_livechat.embed_assets_unit_tests_setup': [
            'hr_holidays/static/tests/hr_holidays_test_helpers.js',
            'hr_holidays/static/tests/mock_server/**/*',
        ],
        'mail.assets_public': [
            'hr_holidays/static/src/core/common/**/*',
        ],
        "portal.assets_chatter_helpers": [
            "hr_holidays/static/src/core/common/**/*",
        ],
        'web.assets_unit_tests': [
            'hr_holidays/static/tests/**/*',
            ('remove', 'hr_holidays/static/tests/tours/**/*'),
        ],
        'web.assets_tests': [
            '/hr_holidays/static/tests/tours/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
