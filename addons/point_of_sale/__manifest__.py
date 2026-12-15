# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Point of Sale',
    'version': '1.0.2',
    'category': 'Sales/Point of Sale',
    'sequence': 40,
    'summary': 'Handle checkouts and payments for shops and restaurants.',
    'depends': [
        'resource',
        'product',
        'account',
        'barcodes_gs1_nomenclature',
        'html_editor',
        'digest',
        'phone_validation',
        'google_address_autocomplete',
        'base_report_wkhtmltox',
        'iot_webserial',
    ],
    'data': [
        'security/point_of_sale_security.xml',
        'data/default_barcode_patterns.xml',
        'data/digest_data.xml',
        'data/pos_note_data.xml',
        'data/point_of_sale_tour.xml',
        'data/mail_template_data.xml',
        'data/ir_config_parameter_data.xml',
        'wizard/pos_details.xml',
        'wizard/pos_payment.xml',
        'wizard/pos_daily_sales_reports.xml',
        'wizard/pos_confirmation_wizard.xml',
        'wizard/pos_make_invoice.xml',
        'wizard/pos_price_inclusion_wizard.xml',
        'views/pos_assets_index.xml',
        'views/point_of_sale_report.xml',
        'views/point_of_sale_view.xml',
        'views/pos_note_view.xml',
        'views/pos_order_view.xml',
        'views/pos_category_view.xml',
        'views/product_combo_views.xml',
        'views/product_pricelist_view.xml',
        'views/product_view.xml',
        'views/account_journal_view.xml',
        'views/pos_payment_method_views.xml',
        'views/pos_payment_views.xml',
        'views/pos_config_view.xml',
        'views/pos_bill_view.xml',
        'views/pos_session_view.xml',
        'views/point_of_sale_sequence.xml',
        'data/point_of_sale_data.xml',
        'views/pos_order_report_view.xml',
        'views/digest_views.xml',
        'views/res_partner_view.xml',
        'views/report_userlabel.xml',
        'views/report_saledetails.xml',
        'views/pos_preset_view.xml',
        'views/point_of_sale_dashboard.xml',
        'views/report_invoice.xml',
        'views/pos_printer_view.xml',
        'views/pos_ticket_view.xml',
        'views/res_config_settings_views.xml',
        'views/customer_display_index.xml',
        'views/account_move_views.xml',
        'views/pos_session_sales_details.xml',
        'views/product_tag_views.xml',
        'receipt/pos_receipt_common.xml',  # needed in the backend and frontend
        'receipt/pos_order_receipt.xml',  # needed in the backend and frontend
        'receipt/pos_order_change_receipt.xml',  # needed in the backend and frontend
        'receipt/pos_order_change_receipt_zpl.xml',  # needed in the backend and frontend
        'receipt/pos_tip_receipt.xml',  # needed in the backend and frontend
        'receipt/pos_cash_move_receipt.xml',  # needed in the backend and frontend
        'receipt/pos_sale_details_receipt.xml',  # needed in the backend and frontend
        'data/ir_cron_data.xml',
        'security/ir.access.csv',
    ],
    'demo': [
        'data/demo_data.xml',
    ],
    'other_files': [
        'data/orders_demo.xml',
        'data/scenarios/bakery_category_data.xml',
        'data/scenarios/bakery_data.xml',
        'data/scenarios/clothes_category_data.xml',
        'data/scenarios/clothes_data.xml',
        'data/scenarios/furniture_category_data.xml',
        'data/scenarios/furniture_data.xml',
    ],
    'application': True,
    'website': 'https://www.odoo.com/app/point-of-sale-shop',
    'assets': {

        # In general, you DON'T NEED to declare new assets here, just put the
        # files in the proper directory. In rare cases, the order of scss files
        # matter and in that case you'll need to add it to the bundle in the
        # correct spot.
        #
        # Files in /static/src/backend will be loaded in the backend
        # Files in /static/src/app will be loaded in the PoS UI
        # Files in /static/tests/tours will be loaded in the backend in test mode
        # Files in /static/tests/unit will be loaded in the unit tests

        # web assets
        'web.assets_backend': [
            'point_of_sale/static/src/scss/pos_dashboard.css',
            'point_of_sale/static/src/backend/tours/point_of_sale.js',
            'point_of_sale/static/src/backend/pos_onboarding_scenarios/*',
            ('remove', 'point_of_sale/static/src/backend/pos_onboarding_scenarios/*.dark.css'),
            'point_of_sale/static/src/backend/lna_checklist/*',
            'point_of_sale/static/src/backend/pos_payment_provider_cards/*',
            'point_of_sale/static/src/app/hooks/hooks.js',
            'point_of_sale/static/src/backend/many2many_placeholder_list_view/*',
            'point_of_sale/static/src/backend/views/**/*',
            ('remove', 'point_of_sale/static/src/backend/views/pivot/*'),
            ('remove', 'point_of_sale/static/src/backend/views/graph/*'),
            'point_of_sale/static/src/backend/test_epos/*',
            'point_of_sale/static/src/app/utils/init_lna.js',
            'point_of_sale/static/src/backend/pos_open_ui_button/*',
            'point_of_sale/static/src/backend/print_receipt/*',
            'point_of_sale/static/src/app/utils/printer/base_printer.js',
            'point_of_sale/static/src/app/utils/printer/epson_printer.js',
        ],
        'web.assets_backend_lazy': [
            'point_of_sale/static/src/backend/views/pivot/*',
            'point_of_sale/static/src/backend/views/graph/*',
        ],
        "web.assets_web_dark": [
            'point_of_sale/static/src/scss/pos_dashboard.dark.css',
            'point_of_sale/static/src/backend/pos_onboarding_scenarios/pos_onboarding_scenarios.dark.css',
        ],
        'web.assets_tests': [
            'point_of_sale/static/tests/pos/tours/**/*',
            'point_of_sale/static/tests/generic_helpers/**/*',
            'point_of_sale/static/src/utils.js',
        ],
        'web.assets_unit_tests_setup': [
            ('include', 'point_of_sale.assets_prod'),
            ('remove', 'point_of_sale/static/src/app/main.js'),

            # Remove CSS files since we're not testing the UI with hoot in PoS
            # CSS files make html_editor tests fail
            ('remove', 'point_of_sale/static/src/css/*.css'),

            # Adding error handler back since they are removed in the prod bundle
            'web/static/src/core/errors/error_handlers.js',
            'web/static/src/core/dialog/dialog.css',
            'point_of_sale/static/src/backend/views/**/*',
            'point_of_sale/static/src/backend/print_receipt/**/*',

            'point_of_sale/static/src/customer_display/**/*',
            ('remove', 'point_of_sale/static/src/customer_display/root.js'),
            ('remove', 'point_of_sale/static/src/customer_display/styles.css'),
        ],
        'web.assets_unit_tests': [
            'point_of_sale/static/tests/unit/**/*',
        ],

        # PoS assets
        'point_of_sale.base_app': [
            ("include", "web._assets_helpers"),
            ("include", "web._assets_backend_helpers"),
            "web/static/src/scss/pre_variables.scss",
            "web/static/lib/bootstrap/scss/_variables.scss",
            'web/static/lib/bootstrap/scss/_maps.scss',
            ("include", "web._assets_bootstrap_backend"),
            ('include', 'web._assets_core'),
            "point_of_sale/static/src/app/plugins/offline_plugin.js",
            ("remove", "web/static/src/core/debug/**/*"),
            ('include', 'web.icons_fonts'),
            "web/static/src/views/fields/formatters.js",
            "point_of_sale/static/src/utils.js",
            'bus/static/src/services/bus_plugin.js',
            'bus/static/src/services/worker_plugin.js',
            'bus/static/src/bus_parameters_plugin.js',
            'bus/static/src/multi_tab_plugin.js',
            'bus/static/src/multi_tab_shared_worker_plugin.js',
            'bus/static/src/multi_tab_fallback_plugin.js',
            'bus/static/src/workers/*',
        ],

        # Payment terminal assets, also loaded by pos_self_order
        'point_of_sale.payment_terminals': [
            'point_of_sale/static/src/app/utils/payment/payment_interface.js',
        ],

        # Main PoS assets, they are loaded in the PoS UI
        'point_of_sale._assets_pos': [
            'web/static/src/scss/functions.scss',

            # JS boot
            'web/static/src/module_loader.js',
            # libs (should be loaded before framework)
            'point_of_sale/static/lib/**/*',
            'web/static/lib/luxon/luxon.js',
            'web/static/src/libs/luxon.js',
            'web/static/lib/owl/owl.js',
            'web/static/src/owl2/owl3_compatibility_layer.js',
            'web/static/src/owl2/utils.js',
            'web/static/lib/owl/odoo_module.js',
            'web/static/lib/zxing-library/zxing-library.js',


            ('include', 'point_of_sale.base_app'),

            'web/static/src/core/colorlist/colorlist.css',
            'web/static/src/webclient/webclient_layout.css',

            'web/static/src/webclient/icons.scss',

            # scss variables and utilities
            'web/static/src/scss/bootstrap_overridden.scss',
            'web/static/fonts/fonts.scss',
            "web/static/src/scss/ui.scss",

            ('remove', 'web/static/src/core/errors/error_handlers.js'),  # error handling in PoS is different from the webclient
            ('remove', '/web/static/src/core/dialog/dialog.css'),
            'web/static/src/core/currency.js',
            # barcode scanner
            'barcodes/static/src/barcode_plugin.js',
            'barcodes/static/src/js/barcode_parser.js',
            'barcodes_gs1_nomenclature/static/src/js/barcode_parser.js',
            'barcodes_gs1_nomenclature/static/src/js/barcode_plugin.js',
            'barcodes_gs1_nomenclature/static/src/js/epc_model.js',
            'barcodes_gs1_nomenclature/static/src/js/epc_utils.js',
            # report download utils
            'web/static/src/webclient/actions/reports/utils.js',
            # PoS files
            'point_of_sale/static/src/**/*',
            ('remove', 'point_of_sale/static/src/backend/**/*'),
            ('remove', 'point_of_sale/static/src/customer_display/**/*'),
            ('remove', 'point_of_sale/static/src/**/*.dark.css'),
            ('include', 'point_of_sale.payment_terminals'),
            # main.js boots the pos app, it is only included in the prod bundle as tests mount the app themselves
            ('remove', 'point_of_sale/static/src/app/main.js'),
            ("include", "point_of_sale.base_tests"),
            # account
            'account/static/src/helpers/*.js',
            'account/static/src/services/account_move_service.js',

            'mail/static/src/core/common/sound_effects_plugin.js',
            "web/static/src/core/browser/router.js",
            "web/static/src/core/debug/**/*",
            'web/static/src/model/**/*',
            'web/static/src/views/**/*',
            ('remove', 'web/static/src/views/**/*.dark.css'),
            'web/static/src/search/**/*',
            'web/static/src/webclient/actions/**/*',
            ('remove', 'web/static/src/webclient/actions/reports/report_layouts.scss'),
            ('remove', 'web/static/src/webclient/actions/**/*css'),
            'google_address_autocomplete/static/src/**/*',
            'point_of_sale/static/src/backend/pos_res_partner_view/*',
            'iot_webserial/static/src/web_serial_*.js',
        ],
        'point_of_sale.base_tests': [
            ('include', 'web_tour.assets'),
        ],
        # Bundle that starts the pos, loaded on /pos/ui
        'point_of_sale.assets_prod': [
            ('include', 'point_of_sale._assets_pos'),
            'point_of_sale/static/src/app/main.js',
        ],
        'point_of_sale.assets_prod_dark': [
            ('include', 'point_of_sale.assets_prod'),
            'point_of_sale/static/src/app/**/*.dark.css',
        ],
        'point_of_sale.customer_display_assets': [
            ('include', 'point_of_sale.base_app'),
            "point_of_sale/static/src/app/components/odoo_logo/*",
            "point_of_sale/static/src/app/utils/use_timed_press.js",
            "point_of_sale/static/src/utils.js",
            "point_of_sale/static/src/customer_display/**/*",
            "point_of_sale/static/src/app/hooks/time_hook.js",
            "point_of_sale/static/src/app/pos_app.css",
            "point_of_sale/static/src/app/screens/login_screen/login_screen.css",
            "point_of_sale/static/src/app/components/price_formatter/**/*",
            "point_of_sale/static/src/app/components/tip_selector/**/*",
            # Number popup of the tip screen, and its dependencies
            "point_of_sale/static/src/app/components/numpad/**/*",
            "point_of_sale/static/src/app/components/popups/number_popup/**/*",
            "point_of_sale/static/src/app/plugins/pos_number_buffer_plugin.js",
            "barcodes/static/src/barcode_plugin.js",
            "mail/static/src/core/common/sound_effects_plugin.js",
            "web/static/src/views/fields/parsers.js",
            "web/static/src/model/relational_model/operation.js",
            # Dialogs styled as in the PoS UI
            "point_of_sale/static/src/app/components/dialog/dialog.css",
            ('remove', 'web/static/src/core/dialog/dialog.css'),
            "point_of_sale/static/src/app/components/validation_animation/**/*",
            "point_of_sale/static/src/app/components/feedback_payment_summary/**/*",
            "point_of_sale/static/src/app/utils/pretty_console_log.js",
        ],
        'point_of_sale.customer_display_assets_dark': [
            ('include', 'point_of_sale.customer_display_assets'),
        ],
        'point_of_sale.customer_display_assets_test': [
            ('include', 'point_of_sale.base_tests'),
            "point_of_sale/static/tests/pos/tours/utils/common.js",
            "point_of_sale/static/tests/generic_helpers/utils.js",
        ],
        'point_of_sale.assets_debug': [
            ('include', 'point_of_sale.base_tests'),
            'point_of_sale/static/tests/generic_helpers/**/*',
            'point_of_sale/static/tests/pos/tours/**/*',
        ],
    },
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
