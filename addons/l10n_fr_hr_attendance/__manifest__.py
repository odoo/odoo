# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'France - Attendances',
    'countries': ['fr'],
    'category': 'Human Resources/Attendances',
    'summary': 'Paid leave counted in the French weekly overtime',
    'description': """
The scheduled hours of the absences of chosen types (the paid leave by default) count toward the 35 hours of the
French weekly overtime rules without being reclassified (Cass. soc. 10/09/2025 n° 23-14.455).
    """,
    'depends': ['hr_attendance'],
    'auto_install': True,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
    'data': [
        'views/hr_time_rule_views.xml',
    ],
    'post_init_hook': '_l10n_fr_hr_attendance_post_init',
}
