{
    'name': 'Translation Mode',
    'category': 'Hidden',
    'summary': "Find the translatable terms of the screen and open them on Weblate",
    'description': """
Translate mode shows translators where each text of the interface comes from.

Activate it with ``?debug=translate``, or from the command palette. In this
mode, every translatable text sent to the browser carries an invisible marker
identifying its term, which is its module and its source. A side panel lists
the terms of the current screen. It tells which ones are untranslated
according to the .po files of their module, outlines them in the page and
links to them on Weblate. Hovering a text shows a card with the same
information.

Reload the tabs opened before turning it on.
""",
    'version': '1.1',
    'depends': ['web'],
    'data': [
        'data/config_parameter.xml',
    ],
    'assets': {
        # The apps other than web are not dependencies: their entries below are only used once
        # the app is installed.

        # Loaded before the module loader clears the debug mode of the session, in the web client,
        # the PoS, the kiosks...
        'web._assets_core': [
            ('before', 'web/static/src/module_loader.js', 'test_translation_mode/static/src/boot/session_debug.js'),
        ],
        # ...and in frontend pages (the website, the frontdesk kiosk...).
        'web.assets_frontend_minimal': [
            ('before', 'web/static/src/module_loader.js', 'test_translation_mode/static/src/boot/session_debug.js'),
        ],
        # Loaded on every page of the apps below.
        # The rest of translate mode is only loaded in translate mode, by core/loader.js.
        'test_translation_mode._assets_always': [
            'test_translation_mode/static/src/core/**/*',
            'test_translation_mode/static/src/scan/canvas_texts.js',
            'test_translation_mode/static/src/scan/unmarked_texts.js',
        ],
        'test_translation_mode.assets': [
            # The Bootstrap variables its stylesheets use, as web.assets_backend_lazy.
            ('include', 'web._assets_helpers'),
            ('include', 'web._assets_backend_helpers'),
            'web/static/src/scss/pre_variables.scss',
            'web/static/lib/bootstrap/scss/_variables.scss',
            'web/static/lib/bootstrap/scss/_variables-dark.scss',
            'web/static/lib/bootstrap/scss/_maps.scss',
            'test_translation_mode/static/src/scan/**/*',
            ('remove', 'test_translation_mode/static/src/scan/canvas_texts.js'),
            ('remove', 'test_translation_mode/static/src/scan/unmarked_texts.js'),
            'test_translation_mode/static/src/resolve/**/*',
            'test_translation_mode/static/src/ui/**/*',
            'test_translation_mode/static/src/html_field/**/*',
        ],
        'web.assets_backend': [
            ('include', 'test_translation_mode._assets_always'),
            # They are small, and they need the web client, so they are not in the other apps.
            'test_translation_mode/static/src/report/**/*',
        ],
        # Lazy loaded bundle of spreadsheets, when the spreadsheet module is installed.
        'spreadsheet.o_spreadsheet': [
            (
                'after',
                'spreadsheet/static/src/o_spreadsheet/o_spreadsheet.js',
                'test_translation_mode/static/src/spreadsheet/**/*.js',
            ),
        ],
        # The pages of the website, the portal, the login...
        # They get a panel of their own when opened directly, not in the website preview
        # (see loader.js).
        'web.assets_frontend': [
            ('include', 'test_translation_mode._assets_always'),
        ],
        # The apps of the Point of Sale, when installed.
        # These are the PoS (/pos/ui), its self-ordering app (/pos-self),
        # and its customer and preparation displays.
        # They run the same services as the web client, without the actions.
        # The order tracking display is left out, because it is a screen for customers that shows no
        # main components (no panel). So the assets are not added to point_of_sale.base_app,
        # which it includes.
        'point_of_sale._assets_pos': [
            ('include', 'test_translation_mode._assets_always'),
        ],
        'pos_self_order.assets': [
            ('include', 'test_translation_mode._assets_always'),
        ],
        'point_of_sale.customer_display_assets': [
            ('include', 'test_translation_mode._assets_always'),
        ],
        'pos_preparation_display.assets': [
            ('include', 'test_translation_mode._assets_always'),
        ],
        # The attendance kiosk (/hr_attendance/<token>), likewise.
        'hr_attendance.assets_public_attendance': [
            ('include', 'test_translation_mode._assets_always'),
        ],
        # The public signing page (/sign/document/...), likewise.
        'sign.assets_public_sign': [
            ('include', 'test_translation_mode._assets_always'),
        ],
        # The public pages of Discuss (/chat/..., /discuss/channel/...), likewise.
        'mail.assets_public': [
            ('include', 'test_translation_mode._assets_always'),
        ],
        'web.assets_unit_tests': [
            ('include', 'test_translation_mode.assets'),
            'test_translation_mode/static/tests/**/*',
            ('remove', 'test_translation_mode/static/tests/tours/**/*'),
        ],
        'web.assets_tests': [
            'test_translation_mode/static/tests/tours/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
