# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Nepal - Bikram Sambat Calendar',
    'countries': ['np'],
    'description': """
Bikram Sambat calendar for Nepal: conversion tools and a BS date picker for the date fields.
    """,
    'category': 'Hidden',
    'depends': [
        'web',
    ],
    'assets': {
        'web.assets_backend': [
            'l10n_np_calendar/static/src/**/*',
        ],
        'web.assets_unit_tests': [
            'l10n_np_calendar/static/tests/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
