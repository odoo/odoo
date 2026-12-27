{
    'name': 'TextSMS',
    'summary': 'Send SMS messages using TextSMS',
    'category': 'Hidden/Tools',
    'description': """
This module allows using TextSMS (textsms.co.ke) as a provider for SMS messaging.
The user has to create an account on textsms.co.ke, have a sender ID approved
and top up their account to start sending SMS messages.
""",
    'depends': [
        'sms',
    ],
    'data': [
        'data/ir_cron_data.xml',
        'views/res_config_settings_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'sms_textsms/static/src/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
