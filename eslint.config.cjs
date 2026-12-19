const fs = require("node:fs");
const path = require("node:path");
const { fixupPluginRules, includeIgnoreFile } = require("@eslint/compat");
const css = require("@eslint/css").default;
const js = require("@eslint/js");
const prettierConfig = require("eslint-config-prettier");
const prettier = require("eslint-plugin-prettier");
const globals = require("globals");

// The template is also used in place (test_lint), where the ignore file has not been copied.
const ignoreFile = path.join(__dirname, ".eslint-ignore");

module.exports = [
    ...(fs.existsSync(ignoreFile) ? [includeIgnoreFile(ignoreFile)] : []),
    {
        linterOptions: {
            reportUnusedDisableDirectives: "off",
        },
    },
    { files: ["**/*.js"], ...js.configs.recommended },
    { files: ["**/*.js"], ...prettierConfig },
    {
        files: ["**/*.js"],
        plugins: { prettier: fixupPluginRules(prettier) },
        languageOptions: {
            ecmaVersion: 2022,
            sourceType: "module",
            globals: {
                ...globals.browser,
                odoo: "readonly",
                $: "readonly",
                jQuery: "readonly",
                Chart: "readonly",
                fuzzy: "readonly",
                StackTrace: "readonly",
                luxon: "readonly",
                py: "readonly",
                FullCalendar: "readonly",
                ScrollSpy: "readonly",
                module: "readonly",
                chai: "readonly",
                describe: "readonly",
                it: "readonly",
                mocha: "readonly",
                DOMPurify: "readonly",
                Prism: "readonly",
                SIP: "readonly",

                Alert: "readonly",
                Collapse: "readonly",
                Dropdown: "readonly",
                Modal: "readonly",
                Offcanvas: "readonly",
                Popover: "readonly",
                Tooltip: "readonly",
            },
        },
        rules: {
            "prettier/prettier": [
                "error",
                {
                    tabWidth: 4,
                    semi: true,
                    singleQuote: false,
                    printWidth: 100,
                    endOfLine: "auto",
                },
            ],
            "no-undef": "error",
            "no-restricted-globals": ["error", "event", "self"],
            "no-const-assign": ["error"],
            "no-debugger": ["error"],
            "no-dupe-class-members": ["error"],
            "no-dupe-keys": ["error"],
            "no-dupe-args": ["error"],
            "no-dupe-else-if": ["error"],
            "no-unsafe-negation": ["error"],
            "no-duplicate-imports": ["error"],
            "valid-typeof": ["error"],
            "no-unused-vars": [
                "error",
                { vars: "all", args: "none", ignoreRestSiblings: false, caughtErrors: "all" },
            ],
            curly: ["error", "all"],
            "no-restricted-syntax": [
                "error",
                {
                    selector: "CallExpression[callee.name='useEffect'][arguments.length>1]",
                    message:
                        "Owl 3 useEffect takes a single callback: the dependency argument is silently ignored. Read the signals inside the callback, or use useOnChange.",
                },
                {
                    selector:
                        "CallExpression[callee.name='useEffect'] > :function:first-child[params.length>0]",
                    message:
                        "Owl 3 calls the useEffect callback without arguments: declared parameters are always undefined.",
                },
            ],
            "prefer-const": [
                "error",
                {
                    destructuring: "all",
                    ignoreReadBeforeAssign: true,
                },
            ],
            "arrow-body-style": ["error", "as-needed"],
            "no-redeclare": ["error", { builtinGlobals: false }],
            "no-inner-declarations": ["error", "functions", { blockScopedFunctions: "disallow" }],
            "no-constant-binary-expression": "off",
            "no-empty-static-block": "off",
            "no-unused-private-class-members": "off",
            "no-unassigned-vars": "off",
            "no-useless-assignment": "off",
            "preserve-caught-error": "off",
        },
    },
    {
        files: ["**/bus_worker_script.js"],
        languageOptions: { globals: globals.sharedWorker },
    },
    {
        files: ["**/tick_worker.js"],
        languageOptions: { globals: globals.worker },
    },
    {
        files: ["**/worklets/*.js", "**/*_worklet.js"],
        languageOptions: { globals: globals.audioWorklet },
    },
    {
        files: ["**/service_worker.js"],
        languageOptions: { globals: globals.serviceworker },
    },
    {
        files: ["**/*.css"],
        ignores: [
            "**/static/lib/**",
            "**/o_spreadsheet/o_spreadsheet.css",
            // nesting that @eslint/css cannot parse yet
            "**/account_asset/static/src/scss/account_asset.css",
            "**/ai/static/src/editor/embedded_components/core/voice_transcription.css",
            "**/ai/static/src/views/fields/call_debrief/call_debrief.css",
            "**/appointment/static/src/scss/appointment_type_views.css",
            "**/appointment/static/src/scss/web_calendar.css",
            "**/hr_holidays/static/src/scss/time_off.css",
            "**/mail/static/src/core/common/chat_window.css",
            "**/mail/static/src/core/common/message.css",
            "**/mail/static/src/core/common/thread.css",
            "**/mail/static/src/discuss/call/common/call_presentation_bar.css",
            "**/social/static/src/scss/social.css",
            "**/social_linkedin/static/src/scss/social_linkedin.css",
            "**/social_twitter/static/src/scss/social_twitter.css",
            "**/spreadsheet/static/src/global_filters/components/filter_value/filter_value.css",
            "**/spreadsheet_dashboard/static/src/bundle/chart/chart_menu.css",
            "**/web/static/src/core/file_viewer/file_viewer.css",
            "**/web/static/src/views/list/list_renderer.css",
            "**/web_enterprise/static/src/core/switcher/switcher.css",
            "**/web_enterprise/static/src/views/fields/phone/phone_install_dialog.css",
            "**/web_studio/static/src/client_action/report_editor/qweb_table_plugin.css",
            "**/web_studio/static/src/client_action/view_editor/editors/form/form_editor_renderer/form_editor_renderer.css",
            "**/website_event_track_quiz/static/src/scss/event_quiz.css",
            "**/website_sale/static/src/scss/website_sale.css",
            // container conditions @eslint/css does not know yet
            "**/web/static/src/core/bottom_sheet/bottom_sheet.css",
            // valid values mixing var() that @eslint/css resolves with ones it cannot, which it reports as invalid
            "**/hr_referral/static/src/scss/progress_bar.css",
            "**/im_livechat/static/src/core/web/livechat_channel_info_list.css",
            "**/im_livechat/static/src/core/web/notification_item.css",
            "**/mail/static/src/core/common/core.css",
            "**/mail/static/src/core/common/poll.css",
            "**/web/static/src/core/datetime/datetime_picker.css",
            "**/web/static/src/views/calendar/calendar_renderer.css",
            "**/web/static/src/views/calendar/calendar_year/calendar_year_popover.css",
            "**/web/static/src/views/fields/statusbar/statusbar_field.css",
            // mail client exclusive instructions
            "**/mass_mailing/static/src/mail_clients_css/mass_mailing_mail.css",
        ],
        plugins: { css },
        language: "css/css",
        rules: {
            ...css.configs.recommended.rules,
            "css/no-important": "off",
            "css/no-invalid-properties": ["error", { allowUnknownVariables: true }],
            "css/use-baseline": ["warn", { available: "newly" }],
            "css/selector-complexity": ["warn", { disallowPseudoClasses: ["has"] }],
            "no-restricted-syntax": [
                "error",
                {
                    // avoid Sass interpolations and variables, e.g. #{$y} or $y
                    selector: "Raw[value=/#\\{|^[^\"']*\\$[\\w-]/]",
                    message: "Sass syntax is not compiled in css files.",
                },
            ],
        },
    },
    ...(process.env.ODOO_ESLINT_DIFF ? require("eslint-plugin-diff").configs["flat/diff"] : []),
];
