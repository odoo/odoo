# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Newsletter Subscribe Button',
    'summary': 'Attract visitors to subscribe to mailing lists',
    'description': """
This module brings a new building block with a mailing list widget to drop on any page of your website.
On a simple click, your visitors can subscribe to mailing lists managed in the Email Marketing app.
    """,
    'category': 'Website/Website',
    'depends': ['website', 'mass_mailing', 'google_recaptcha'],
    'data': [
        'data/ir_model_data.xml',
        'views/snippets_templates.xml',
        'views/snippets/s_newsletter_benefits_popup.xml',
        'security/ir.access.csv',
    ],
    'auto_install': ['website', 'mass_mailing'],
    'assets': {
        'web.assets_frontend': [
            'website_mass_mailing/static/src/scss/website_mass_mailing.css',
            'website_mass_mailing/static/src/interactions/**/*',
            'website_mass_mailing/static/src/scss/website_mass_mailing_popup.scss',
            'website_mass_mailing/static/src/interactions/fix_newsletter_list_class.edit.js',
        ],
        'website.website_builder_assets': [
            'website_mass_mailing/static/src/plugins/form_option_plugin.js',
            'website_mass_mailing/static/src/website_builder/**/*',
            ('remove', 'website_mass_mailing/static/src/website_builder/**/*.edit.*'),
            ('remove', 'website_mass_mailing/static/src/website_builder/translation/**/*'),
        ],
        'website.website_builder_translation_assets': [
            'website_mass_mailing/static/src/website_builder/translation/**/*',
        ],
        'website.assets_inside_builder_iframe': [
            'website_mass_mailing/static/src/website_builder/mailing_list_subscribe_option.edit.*',
            'website_mass_mailing/static/src/js/**/*.edit.*',
        ],
        'web.assets_tests': [
            'website_mass_mailing/static/tests/tours/**/*',
        ],
        'web.assets_unit_tests': [
            'website_mass_mailing/static/tests/builder/**/*',
            'website_mass_mailing/static/tests/interactions/**/*',
        ],
        'web.assets_unit_tests_setup': [
            'website_mass_mailing/static/src/interactions/**/*',
        ],
        'html_builder.iframe_add_dialog': [
            'website_mass_mailing/static/src/snippets/**/*.preview.scss',
        ],
        'mass_mailing.assets_builder': [
            'website_mass_mailing/static/snippets/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
