# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Web',
    'category': 'Hidden',
    'description': """
Odoo Web core module.
========================

This module provides the core of the Odoo Web Client.
""",
    'depends': ['base'],
    'auto_install': True,
    'data': [
        'views/webclient_templates.xml',
        'views/report_templates.xml',
        'views/base_document_layout_views.xml',
        'views/partner_view.xml',
        'views/speedscope_template.xml',
        'views/memory_template.xml',
        'views/speedscope_config_wizard.xml',
        'views/neutralize_views.xml',
        'views/ir_ui_view_views.xml',
        'data/ir_attachment.xml',
        'data/report_layout.xml',
        'security/ir.access.csv',
    ],
    'assets': {
        # ---------------------------------------------------------------------
        # MAIN BUNDLES
        # ---------------------------------------------------------------------
        # These are the bundles meant to be called via "t-call-assets" in
        # regular XML templates.
        #
        # The convention to name bundles is as following:
        # 1) the name of the first module defining the bundle
        # 2) the prefix "assets_"
        # 3) an arbitrary name, relevant to the content of the bundle.
        #
        # Examples:
        #   > web_editor.assets_snippets_menu = assets needed by components defined in the "web_editor" module.

        'web.assets_emoji': [
            'web/static/src/core/emoji_picker/emoji_data.js'
        ],
        'web.assets_backend': [
            ('include', 'web._assets_helpers'),
            ('include', 'web._assets_backend_helpers'),
            'web/static/src/scss/pre_variables.scss',
            'web/static/lib/bootstrap/scss/_variables.scss',
            'web/static/lib/bootstrap/scss/_variables-dark.scss',
            'web/static/lib/bootstrap/scss/_maps.scss',
            ('include', 'web._assets_bootstrap_backend'),

            ('include', 'web._assets_core'),

            ('include', 'web.icons_fonts'),
            'web/static/src/webclient/navbar/navbar.scss',
            'web/static/src/scss/animation.scss',
            'web/static/src/scss/mimetypes.scss',
            'web/static/src/scss/ui.scss',

            'web/static/src/polyfills/clipboard.js',

            'web/static/lib/popper/popper.js',
            'web/static/lib/bootstrap/js/dist/util/index.js',
            'web/static/lib/bootstrap/js/dist/dom/data.js',
            'web/static/lib/bootstrap/js/dist/dom/event-handler.js',
            'web/static/lib/bootstrap/js/dist/dom/manipulator.js',
            'web/static/lib/bootstrap/js/dist/dom/selector-engine.js',
            'web/static/lib/bootstrap/js/dist/util/config.js',
            'web/static/lib/bootstrap/js/dist/util/component-functions.js',
            'web/static/lib/bootstrap/js/dist/util/backdrop.js',
            'web/static/lib/bootstrap/js/dist/util/focustrap.js',
            'web/static/lib/bootstrap/js/dist/util/sanitizer.js',
            'web/static/lib/bootstrap/js/dist/util/scrollbar.js',
            'web/static/lib/bootstrap/js/dist/util/swipe.js',
            'web/static/lib/bootstrap/js/dist/util/template-factory.js',
            'web/static/lib/bootstrap/js/dist/base-component.js',
            'web/static/lib/bootstrap/js/dist/alert.js',
            'web/static/lib/bootstrap/js/dist/button.js',
            'web/static/lib/bootstrap/js/dist/carousel.js',
            'web/static/lib/bootstrap/js/dist/collapse.js',
            'web/static/lib/bootstrap/js/dist/dropdown.js',
            'web/static/lib/bootstrap/js/dist/modal.js',
            'web/static/lib/bootstrap/js/dist/offcanvas.js',
            'web/static/lib/bootstrap/js/dist/tooltip.js',
            'web/static/lib/bootstrap/js/dist/popover.js',
            'web/static/lib/bootstrap/js/dist/scrollspy.js',
            'web/static/lib/bootstrap/js/dist/tab.js',
            'web/static/lib/bootstrap/js/dist/toast.js',
            'web/static/src/libs/bootstrap.js',

            'web/static/lib/dompurify/DOMpurify.js',

            'base/static/src/css/modules.css',

            'web/static/src/model/**/*',
            'web/static/src/search/**/*',
            'web/static/src/webclient/icons.scss', # variables required in list_controller.scss
            'web/static/src/views/**/*',
            ('remove', 'web/static/src/views/graph/**'),
            ('remove', 'web/static/src/views/pivot/**'),

            'web/static/src/webclient/**/*',
            ('remove', 'web/static/src/webclient/clickbot/clickbot.js'), # lazy loaded
            ('remove', 'web/static/src/views/form/button_box/*.scss'),

            # remove the report code and whitelist only what's needed
            ('remove', 'web/static/src/webclient/actions/reports/**/*'),
            'web/static/src/webclient/actions/reports/*.js',
            'web/static/src/webclient/actions/reports/*.xml',

            'web/static/src/scss/ace.css',
            'web/static/src/scss/base_document_layout.css',

            'base/static/src/scss/res_partner.css',
            'base/static/src/scss/res_users.css',

            # Form style should be computed before
            'web/static/src/views/form/button_box/*.scss',

            # Don't include dark mode files in light mode
            ('remove', 'web/static/src/**/*.dark.css'),
        ],
        'web.assets_backend_lazy': [
            ('include', 'web._assets_helpers'),
            ('include', 'web._assets_backend_helpers'),
            'web/static/src/scss/pre_variables.scss',
            'web/static/lib/bootstrap/scss/_variables.scss',
            'web/static/lib/bootstrap/scss/_variables-dark.scss',
            'web/static/lib/bootstrap/scss/_maps.scss',

            'web/static/src/views/graph/**',
            'web/static/src/views/pivot/**',
        ],
        'web.assets_backend_lazy_dark': [
            ('include', 'web.assets_backend_lazy'),
        ],
        'web.assets_web': [
            ('include', 'web.assets_backend'),
            'web/static/src/main.js',
            'web/static/src/start.js',
        ],
        'web.assets_frontend_minimal': [
            'web/static/src/polyfills/object.js',
            'web/static/src/polyfills/array.js',
            'web/static/src/polyfills/promise.js',
            'web/static/src/module_loader.js',
            'web/static/src/polyfills/set.js',
            'web/static/src/polyfills/map.js',
            'web/static/src/session.js',
            'web/static/src/core/browser/cookie.js',
            'web/static/src/core/utils/ui.js',
            'web/static/src/public/utils.js',
            'web/static/src/public/lazyloader.js',
        ],
        'web.assets_frontend': [
            # TODO the 'assets_frontend' bundle now includes 'assets_common'
            # files directly. That work was however a good opportunity to start
            # removing the files that are not needed anymore in frontend layouts
            # but it was not done: all common files were simply put in this
            # bundle. We'll have to optimize that.

            ('include', 'web._assets_helpers'),
            ('include', 'web._assets_frontend_helpers'),

            'web/static/src/scss/pre_variables.scss',
            'web/static/lib/bootstrap/scss/_variables.scss',
            'web/static/lib/bootstrap/scss/_variables-dark.scss',
            'web/static/lib/bootstrap/scss/_maps.scss',
            'web/static/lib/luxon/luxon.js',
            'web/static/src/libs/luxon.js',

            ('include', 'web._assets_bootstrap_frontend'),
            'web/static/src/scss/css_variables.scss',

            ('include', 'web.icons_fonts'),
            'web/static/src/webclient/navbar/navbar.scss',
            'web/static/src/scss/animation.scss',
            'web/static/src/scss/base_frontend.css',
            'web/static/src/scss/mimetypes.scss',
            'web/static/src/scss/ui.scss',
            'web/static/src/views/fields/signature/signature_field.css',

            ('include', 'web.assets_frontend_minimal'),

            'web/static/lib/owl/owl.js',
            'web/static/src/owl2/owl3_compatibility_layer.js',
            'web/static/src/owl2/utils.js',
            'web/static/lib/owl/odoo_module.js',
            'web/static/lib/popper/popper.js',
            'web/static/lib/bootstrap/js/dist/util/index.js',
            'web/static/lib/bootstrap/js/dist/dom/data.js',
            'web/static/lib/bootstrap/js/dist/dom/event-handler.js',
            'web/static/lib/bootstrap/js/dist/dom/manipulator.js',
            'web/static/lib/bootstrap/js/dist/dom/selector-engine.js',
            'web/static/lib/bootstrap/js/dist/util/config.js',
            'web/static/lib/bootstrap/js/dist/util/component-functions.js',
            'web/static/lib/bootstrap/js/dist/util/backdrop.js',
            'web/static/lib/bootstrap/js/dist/util/focustrap.js',
            'web/static/lib/bootstrap/js/dist/util/sanitizer.js',
            'web/static/lib/bootstrap/js/dist/util/scrollbar.js',
            'web/static/lib/bootstrap/js/dist/util/swipe.js',
            'web/static/lib/bootstrap/js/dist/util/template-factory.js',
            'web/static/lib/bootstrap/js/dist/base-component.js',
            'web/static/lib/bootstrap/js/dist/alert.js',
            'web/static/lib/bootstrap/js/dist/button.js',
            'web/static/lib/bootstrap/js/dist/carousel.js',
            'web/static/lib/bootstrap/js/dist/collapse.js',
            'web/static/lib/bootstrap/js/dist/dropdown.js',
            'web/static/lib/bootstrap/js/dist/modal.js',
            'web/static/lib/bootstrap/js/dist/offcanvas.js',
            'web/static/lib/bootstrap/js/dist/tooltip.js',
            'web/static/lib/bootstrap/js/dist/popover.js',
            'web/static/lib/bootstrap/js/dist/scrollspy.js',
            'web/static/lib/bootstrap/js/dist/tab.js',
            'web/static/lib/bootstrap/js/dist/toast.js',
            'web/static/src/libs/bootstrap.js',

            'web/static/src/env.js',
            'web/static/src/core/**/*',  # Note that 'web/static/src/core/utils/ui.js' is included in assets_frontend_minimal already
            ('remove', 'web/static/src/core/commands/**/*'),
            ('remove', 'web/static/src/core/debug/debug_menu.js'),
            ('remove', 'web/static/src/core/**/*.dark.css'),
            ('remove', 'web/static/src/core/emoji_picker/emoji_data.js'),
            ('remove', 'web/static/src/core/emoji_picker/emoji_picker.*'),
            ('remove', 'web/static/src/core/emoji_picker/frequent_emoji_plugin.js'),
            # backend only components, not used by the public pages
            ('remove', 'web/static/src/core/barcode/**/*'),
            ('remove', 'web/static/src/core/domain_selector/**/*'),
            ('remove', 'web/static/src/core/domain_selector_dialog/**/*'),
            ('remove', 'web/static/src/core/expression_editor/**/*'),
            ('remove', 'web/static/src/core/expression_editor_dialog/**/*'),
            ('remove', 'web/static/src/core/model_field_selector/**/*'),
            ('remove', 'web/static/src/core/record_selectors/**/*'),
            ('remove', 'web/static/src/core/tree_editor/**/*'),
            # components and helpers only imported by the views and the backend
            ('remove', 'web/static/src/core/utils/nested_sortable.js'),
            ('remove', 'web/static/src/core/colors/colors.js'),
            ('remove', 'web/static/src/core/virtual_grid_hook.js'),
            ('remove', 'web/static/src/core/model_selector/model_selector.js'),
            ('remove', 'web/static/src/core/model_selector/model_selector.xml'),
            ('remove', 'web/static/src/core/signature/signature_viewer.js'),
            ('remove', 'web/static/src/core/signature/signature_viewer.xml'),
            ('remove', 'web/static/src/core/ir_ui_view_code_editor/code_editor.js'),
            ('remove', 'web/static/src/core/file_input/file_input.js'),
            ('remove', 'web/static/src/core/file_input/file_input.xml'),
            ('remove', 'web/static/src/core/file_upload/file_upload_progress_record.js'),
            ('remove', 'web/static/src/core/file_upload/file_upload_progress_record.xml'),
            ('remove', 'web/static/src/core/file_upload/file_upload_progress_container.js'),
            ('remove', 'web/static/src/core/file_upload/file_upload_progress_container.xml'),
            ('remove', 'web/static/src/core/context.js'),
            ('remove', 'web/static/src/core/datetime/datetime_input.js'),
            ('remove', 'web/static/src/core/datetime/datetime_input.xml'),
            ('remove', 'web/static/src/core/dropdown/accordion_item.js'),
            ('remove', 'web/static/src/core/dropdown/accordion_item.xml'),
            ('remove', 'web/static/src/core/tags_list/tags_list.js'),
            ('remove', 'web/static/src/core/tags_list/tags_list.xml'),
            ('remove', 'web/static/src/core/tags_list/avatar_tag.js'),
            ('remove', 'web/static/src/core/tags_list/avatar_tag.xml'),
            ('remove', 'web/static/src/core/tags_list/badge_tag_dot.js'),
            ('remove', 'web/static/src/core/tags_list/badge_tag_dot.xml'),
            ('remove', 'web/static/src/core/colorlist/colorlist.js'),
            ('remove', 'web/static/src/core/colorlist/colorlist.xml'),
            ('remove', 'web/static/src/core/utils/chart_hook.js'),
            ('remove', 'web/static/src/core/utils/draggable.js'),
            ('remove', 'web/static/src/core/debug/debug_utils.js'),
            'web/static/src/css/**/*',
            'web/static/src/core/commands/default_providers.js',
            'web/static/src/core/commands/command_palette.js',
            'web/static/src/public/**/*.js',
            'web/static/src/public/**/*.xml',
            ('remove', 'web/static/src/public/database_manager.js'),
        ],
        'web.assets_frontend_lazy': [
            ('include', 'web.assets_frontend'),
            # Remove assets_frontend_minimal
            ('remove', 'web/static/src/polyfills/object.js'),
            ('remove', 'web/static/src/polyfills/array.js'),
            ('remove', 'web/static/src/polyfills/promise.js'),
            ('remove', 'web/static/src/polyfills/set.js'),
            ('remove', 'web/static/src/polyfills/map.js'),
            ('remove', 'web/static/src/module_loader.js'),
            ('remove', 'web/static/src/session.js'),
            ('remove', 'web/static/src/core/browser/cookie.js'),
            ('remove', 'web/static/src/core/utils/ui.js'),
            ('remove', 'web/static/src/public/utils.js'),
            ('remove', 'web/static/src/public/lazyloader.js'),
        ],
        'web.report_assets_common': [
            # Include some helpers early to define $enable-rfs before
            # _mixin file and use primary_variables in bs_overridden_report
            'web/static/src/scss/functions.scss',
            'web/static/src/scss/utils.scss',
            ('include', 'web._assets_primary_variables'),
            ('include', 'web._assets_secondary_variables'),

            'web/static/src/webclient/actions/reports/bootstrap_overridden_report.scss',
            ('include', 'web._assets_helpers'),
            ('include', 'web._assets_backend_helpers'),
            'web/static/src/scss/pre_variables.scss',
            'web/static/lib/bootstrap/scss/_variables.scss',
            'web/static/lib/bootstrap/scss/_variables-dark.scss',
            'web/static/lib/bootstrap/scss/_maps.scss',

            ('include', 'web._assets_bootstrap_backend'),
            ('remove', 'web/static/src/scss/utilities_custom_backend.scss'),
            ('remove', 'web/static/src/scss/bootstrap_review_backend.scss'),
            ('after', 'web/static/src/scss/utilities_custom.scss', 'web/static/src/webclient/actions/reports/utilities_custom_report.scss'),

            'web/static/lib/popper/popper.js',
            'web/static/lib/bootstrap/js/dist/util/index.js',
            'web/static/lib/bootstrap/js/dist/dom/data.js',
            'web/static/lib/bootstrap/js/dist/dom/event-handler.js',
            'web/static/lib/bootstrap/js/dist/dom/manipulator.js',
            'web/static/lib/bootstrap/js/dist/dom/selector-engine.js',
            'web/static/lib/bootstrap/js/dist/util/config.js',
            'web/static/lib/bootstrap/js/dist/util/component-functions.js',
            'web/static/lib/bootstrap/js/dist/util/backdrop.js',
            'web/static/lib/bootstrap/js/dist/util/focustrap.js',
            'web/static/lib/bootstrap/js/dist/util/sanitizer.js',
            'web/static/lib/bootstrap/js/dist/util/scrollbar.js',
            'web/static/lib/bootstrap/js/dist/util/swipe.js',
            'web/static/lib/bootstrap/js/dist/util/template-factory.js',
            'web/static/lib/bootstrap/js/dist/base-component.js',
            'web/static/lib/bootstrap/js/dist/alert.js',
            'web/static/lib/bootstrap/js/dist/button.js',
            'web/static/lib/bootstrap/js/dist/carousel.js',
            'web/static/lib/bootstrap/js/dist/collapse.js',
            'web/static/lib/bootstrap/js/dist/dropdown.js',
            'web/static/lib/bootstrap/js/dist/modal.js',
            'web/static/lib/bootstrap/js/dist/offcanvas.js',
            'web/static/lib/bootstrap/js/dist/tooltip.js',
            'web/static/lib/bootstrap/js/dist/popover.js',
            'web/static/lib/bootstrap/js/dist/scrollspy.js',
            'web/static/lib/bootstrap/js/dist/tab.js',
            'web/static/lib/bootstrap/js/dist/toast.js',

            'base/static/src/css/description.css',
            ('include', 'web.icons_fonts'),
            'web/static/src/webclient/actions/reports/icons_report.scss',
            'web/static/fonts/fonts.scss',

            'web/static/src/webclient/actions/reports/bootstrap_review_report.scss',
            'web/static/src/webclient/actions/reports/report.scss',
            'web/static/src/webclient/actions/reports/report_tables.scss',
            'web/static/src/webclient/actions/reports/report_layouts.scss',
            'web/static/asset_styles_company_report.scss',
        ],
        'web.report_assets_pdf': [
            'web/static/src/webclient/actions/reports/reset.min.css',
        ],

        'web.ace_lib': [
            "web/static/lib/ace/ace.js",
            "web/static/lib/ace/ext-searchbox.js",
            "web/static/lib/ace/mode-javascript.js",
            "web/static/lib/ace/mode-xml.js",
            "web/static/lib/ace/mode-qweb.js",
            "web/static/lib/ace/mode-python.js",
            "web/static/lib/ace/mode-scss.js",
            "web/static/lib/ace/mode-json.js",
            "web/static/lib/ace/theme-monokai.js",
        ],

        # ---------------------------------------------------------------------
        # "DIRECT PRINT" BUNDLE
        # ---------------------------------------------------------------------
        "web.assets_web_print": [
            'web/static/src/scss/functions.scss',
            'web/static/src/scss/primary_variables_print.scss',

            'web/static/src/**/*.print_variables.scss',
            ('include', 'web.assets_backend'),
        ],

        # ---------------------------------------------------------------------
        # COLOR SCHEME BUNDLES
        # ---------------------------------------------------------------------
        "web.assets_web_dark": [
            ('include', 'web.assets_web'),
            'web/static/src/**/*.dark.css',
        ],

        # ---------------------------------------------------------------------
        # SUB BUNDLES
        # ---------------------------------------------------------------------
        # These bundles can be used by main bundles but are not supposed to be
        # called directly from XML templates.
        #
        # Their naming conventions are similar to those of the main bundles,
        # with the addition of a prefixed underscore to reflect the "private"
        # aspect.

        # Bare javascript essentials: module loader, core folder and core libs
        'web._assets_core': [
            # module loader
            'web/static/src/module_loader.js',
            # libs
            'web/static/lib/luxon/luxon.js',
            'web/static/src/libs/luxon.js',
            'web/static/lib/owl/owl.js',
            'web/static/src/owl2/owl3_compatibility_layer.js',
            'web/static/src/owl2/utils.js',
            'web/static/lib/owl/odoo_module.js',
            # core
            'web/static/src/env.js',
            'web/static/src/session.js',
            'web/static/src/core/**/*',
            ('remove', 'web/static/src/core/**/*.dark.css'),
            ('remove', 'web/static/src/core/emoji_picker/emoji_data.js'), # always lazy-loaded
            'web/static/src/css/**/*',
        ],
        'web._assets_primary_variables': [
            'web/static/src/scss/primary_variables.scss',
            'web/static/src/**/*.variables.scss',
        ],
        'web._assets_secondary_variables': [
            'web/static/src/scss/secondary_variables.scss',
        ],
        'web._assets_helpers': [
            'web/static/lib/bootstrap/scss/_functions.scss',
            'web/static/lib/bootstrap/scss/_mixins.scss',
            'web/static/src/scss/functions.scss',
            'web/static/src/scss/mixins_forwardport.scss',
            'web/static/src/scss/bs_mixins_overrides.scss',
            'web/static/src/scss/utils.scss',

            ('include', 'web._assets_primary_variables'),
            ('include', 'web._assets_secondary_variables'),
        ],
        'web._assets_bootstrap': [
            'web/static/src/scss/import_bootstrap.scss',
            'web/static/src/scss/utilities_custom.scss',
            'web/static/lib/bootstrap/scss/utilities/_api.scss',
            'web/static/src/scss/bootstrap_review.scss',
        ],
        'web._assets_bootstrap_backend': [
            ('include', 'web._assets_bootstrap'),
            ('after', 'web/static/src/scss/utilities_custom.scss', 'web/static/src/scss/utilities_custom_backend.scss'),
            'web/static/src/scss/bootstrap_review_backend.scss',
            'web/static/src/scss/css_variables.scss',
        ],
        'web._assets_bootstrap_frontend': [
            ('include', 'web._assets_bootstrap'),
            'web/static/src/scss/bootstrap_review_frontend.scss',
        ],
        'web._assets_backend_helpers': [
            'web/static/src/scss/bootstrap_overridden.scss',
            'web/static/src/scss/bs_mixins_overrides_backend.scss',
        ],
        'web._assets_frontend_helpers': [
            'web/static/src/scss/bootstrap_overridden_frontend.scss',
        ],

        # ---------------------------------------------------------------------
        # TESTS BUNDLES
        # ---------------------------------------------------------------------

        'web.assets_tests': [
            # the bundle "assets_tests" is first called in web.
            'web/static/tests/tours/**/*',
        ],
        'web.__assets_tests_call__': [
            'web/static/tests/ignore_missing_deps/start.js',
            ('include', 'web.assets_tests'),
            'web/static/tests/ignore_missing_deps/stop.js',
        ],
        # Assets for test framework and setup
        'web.assets_unit_tests_setup': [
            'web/static/src/module_loader.js',

            'web/static/lib/owl/owl.js',
            'web/static/src/owl2/owl3_compatibility_layer.js',
            'web/static/src/owl2/utils.js',
            'web/static/lib/owl/odoo_module.js',

            'web/static/lib/hoot/**/*',
            'web/static/lib/hoot-dom/**/*',
            ('remove', 'web/static/lib/hoot/ui/hoot_style.css'),
            ('remove', 'web/static/lib/hoot/tests/**/*'),

            # Applied here to allow libs above to be loaded normally
            'web/static/tests/_framework/hoot_module_loader.js',

            # Assets for features to test (views, services, fields, ...)
            # Typically includes most files in 'web.web.assets_backend'
            ('include', 'web.assets_backend'),
            ('include', 'web.assets_backend_lazy'),

            'web/static/src/polyfills/set.js',
            'web/static/src/public/**/*.js',
            ("remove", 'web/static/src/public/public_root.js'),
            ("remove", 'web/static/src/public/public_root_instance.js'),
            'web/static/src/public/**/*.xml',
            'web/static/tests/public/**/*.xml',
            ('remove', 'web/static/src/public/database_manager.js'),
            ('remove', 'web/static/src/public/error_notifications.js'),
            'web/static/src/webclient/clickbot/clickbot.js',
        ],
        # Lazy-loaded assets needed by test framework when not in headless mode
        'web.assets_unit_tests_setup_ui': [
            "web/static/lib/diff_match_patch/diff_match_patch.js",
            "web/static/lib/prismjs/prism.js",
        ],
        # Unit test files
        'web.assets_unit_tests': [
            'web/static/tests/**/*',

            ('remove', 'web/static/tests/tours/**/*'),
            ('remove', 'web/static/tests/ignore_missing_deps/**/*'),
        ],
        'web.tests_assets': [
            'web/static/src/module_loader.js',

            'web/static/lib/owl/owl.js',
            'web/static/src/owl2/owl3_compatibility_layer.js',
            'web/static/src/owl2/utils.js',
            'web/static/lib/owl/odoo_module.js',
            'web/static/lib/luxon/luxon.js',
            'web/static/src/libs/luxon.js',

            'web/static/src/session.js',
            'web/static/src/core/registry.js',
            'web/static/src/core/assets.js',
            'web/static/src/core/lazy_component.js',
            'web/static/src/core/user.js',
            'web/static/src/core/transition.js',
            'web/static/src/core/currency.js',
            'web/static/src/core/templates.js',
            'web/static/src/core/template_inheritance.js',
            'web/static/src/core/browser/browser.js',
            'web/static/src/core/browser/cookie.js',
            'web/static/src/core/browser/router.js',
            'web/static/src/core/browser/feature_detection.js',
            'web/static/src/core/errors/error_utils.js',
            'web/static/src/core/network/rpc.js',
            'web/static/src/core/utils/ui.js',
            'web/static/src/core/utils/functions.js',
            'web/static/src/core/utils/patch.js',
            'web/static/src/core/utils/arrays.js',
            'web/static/src/core/utils/html.js',
            'web/static/src/core/utils/objects.js',
            'web/static/src/core/utils/strings.js',
            'web/static/src/core/utils/cache.js',
            'web/static/src/core/utils/numbers.js',
            'web/static/src/core/utils/urls.js',
            'web/static/src/core/utils/hooks.js',
            'web/static/src/core/utils/render.js',
            'web/static/src/core/utils/concurrency.js',
            'web/static/src/core/l10n/translation.js',
            'web/static/src/core/l10n/localization.js',
            'web/static/src/core/l10n/dates.js',
            'web/static/src/core/l10n/utils.js',
            'web/static/src/core/l10n/utils/locales.js',
            'web/static/src/core/l10n/utils/format_list.js',
            'web/static/src/core/l10n/utils/normalize.js',
        ],
        'web.assets_clickbot': [
            'web/static/src/webclient/clickbot/clickbot.js',
            'web/static/src/webclient/clickbot/clickbot_overlay.js',
            'web/static/src/webclient/clickbot/clickbot_overlay.xml',
        ],
        "web.chartjs_lib" : [
            '/web/static/lib/Chart/Chart.js',
            '/web/static/lib/chartjs-adapter-luxon/chartjs-adapter-luxon.js',
        ],
        "web.fullcalendar_lib" : [
            '/web/static/lib/fullcalendar/skeleton.css',
            '/web/static/lib/fullcalendar/fullcalendar.global.js',
            '/web/static/lib/fullcalendar/locales-all.global.js',
        ],
        # Icons bundles: material_symbols, odoo_ui_icons and both combined. Only the
        # combination should probably be used. But it is split to allow MS
        # preload on the frontend.
        'web.material_symbols_outlined': [
            '/web/static/src/libs/materialsymbols/material_symbols_outlined_subset.woff2',
            '/web/static/src/libs/materialsymbols/material_symbols_outlined.css',
        ],
        'web.material_symbols_rounded': [
            '/web/static/src/libs/materialsymbols/material_symbols_rounded_subset.woff2',
            '/web/static/src/libs/materialsymbols/material_symbols_rounded.css',
        ],
        'web.material_symbols_sharp': [
            '/web/static/src/libs/materialsymbols/material_symbols_sharp_subset.woff2',
            '/web/static/src/libs/materialsymbols/material_symbols_sharp.css',
        ],
        'web.odoo_ui_icons': [
            '/web/static/lib/odoo_ui_icons/fonts/odoo_ui_icons.woff2',
            '/web/static/lib/odoo_ui_icons/odoo_ui_icons.css',
        ],
        'web.icons_fonts': [
            ('include', 'web.material_symbols_outlined'),
            ('include', 'web.material_symbols_rounded'),
            ('include', 'web.material_symbols_sharp'),
            ('include', 'web.odoo_ui_icons'),
            'web/static/src/webclient/icons_mappings/**',
            'web/static/src/webclient/icons.scss',
        ],
    },
    'bootstrap': True,  # load translations for login screen,
    'author': 'Odoo S.A.',
    'license': 'LGPL-3',
}
