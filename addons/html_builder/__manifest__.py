{
    'name': "HTML Builder",
    'summary': "Generic html builder",
    'description': """
    This addon contains a generic html builder application. It is designed to be
    used by the website builder and mass mailing editor.
    """,

    'author': 'Odoo S.A.',

    'depends': ['html_editor'],

    'assets': {
        'web._assets_primary_variables': [
            'html_builder/static/src/**/*.variables.scss',
        ],
        'web.assets_backend': [
            'html_builder/static/src/utils/keyboard_navigation.js',
            'html_builder/static/src/plugins/link_url_parameters.js',
            'html_builder/static/src/plugins/link_url_parameters.xml',
        ],
        # this bundle is lazy loaded when the editor is ready
        'html_builder.assets': [
            ('include', 'web._assets_helpers'),

            'html_editor/static/src/scss/bootstrap_overridden.scss',
            'web/static/src/scss/pre_variables.scss',
            'web/static/lib/bootstrap/scss/_variables.scss',
            'web/static/lib/bootstrap/scss/_variables-dark.scss',
            'web/static/lib/bootstrap/scss/_maps.scss',
            'web/static/fonts/fonts.scss',
            'html_builder/static/src/**/*',
            ('remove', 'html_builder/static/src/scss/css_variables.scss'),
            ('remove', 'html_builder/static/src/**/*.edit.*'),
            ('remove', 'html_builder/static/src/**/*.dark.css'),
        ],
        'web.assets_frontend': [
            'html_builder/static/src/scss/background.scss'
        ],
        'web.assets_web_dark': [
            'html_builder/static/src/**/*.dark.css',
        ],
        'html_builder.assets_inside_builder_iframe': [
            ('include', 'web._assets_helpers'),

            'web/static/src/scss/bootstrap_overridden.scss',
            'html_builder/static/src/**/*.edit.*',
            'html_editor/static/src/main/translate/translate_plugin.css',
            'html_editor/static/src/main/link/link.css',
            'html_editor/static/src/main/font/color_plugin.css',
        ],
        'html_builder.iframe_add_dialog': [
            ('include', 'web._assets_helpers'),
            ('include', 'web._assets_frontend_helpers'),
            'web/static/src/scss/pre_variables.scss',
            'web/static/lib/bootstrap/scss/_variables.scss',
            'web/static/lib/bootstrap/scss/_variables-dark.scss',
            'web/static/lib/bootstrap/scss/_maps.scss',
            'html_editor/static/src/scss/css_variables.scss',
            'html_builder/static/src/scss/css_variables.scss',
            'html_builder/static/src/snippets/snippet_viewer.scss',
        ],
        'web.assets_unit_tests': [
            'html_builder/static/tests/**/*',
            ('include', 'html_builder.assets'),
        ],
        'web._assets_bootstrap_backend': [
            'html_builder/static/src/scss/css_variables.scss',
        ],
    },
    'license': 'LGPL-3',
}
