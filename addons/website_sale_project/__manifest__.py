# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Website Sale - Project',
    'category': 'Website/Website',
    'summary': 'Create a task for each withdrawal request from your online shop',
    'description': """
Lets you choose a project on the shop's withdrawal request form; each request then creates a task in it.
    """,
    'depends': ['website_sale', 'project'],
    'data': [
        'data/website_sale_project_data.xml',
    ],
    'auto_install': True,
    'assets': {
        'website.website_builder_assets': [
            'website_sale_project/static/src/website_builder/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
