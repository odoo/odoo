import { useEffect } from "@odoo/owl";
import { before, describe, expect, test } from "@odoo/hoot";
import {
    animationFrame,
    drag,
    queryOne,
    runAllTimers,
    setInputFiles,
    waitFor,
} from "@odoo/hoot-dom";
import {
    contains,
    defineActions,
    defineModels,
    fields,
    getService,
    isSmall,
    mockService,
    models,
    mountWebClient,
    onRpc,
    patchWithCleanup,
    serverState,
} from "@web/../tests/web_test_helpers";
import { location } from "@web/core/browser/browser";
import { localization } from "@web/core/l10n/localization";
import { redirect } from "@web/core/utils/urls";
import { ImportAction } from "../src/import_action/import_action";
import { ImportBlockUI } from "../src/import_block_ui";
import { ImportDataProgress } from "../src/import_data_progress/import_data_progress";
import { IMPORT_LANGUAGE_SEPARATOR } from "@base_import/import_model";
import { user } from "@web/core/user";

const FAKE_PREVIEW_HEADERS = ["Foo", "Bar", "Display name"];
const FAKE_PREVIEW_DATA = [
    ["Acme Corporation", "Azure Interior", "Brandon Freeman"],
    ["1", "1", "0"],
    ["Azure Interior"],
];

class Partner extends models.Model {
    name = fields.Char({ translate: true });
    foo = fields.Char();
    bar = fields.Boolean({ model_name: "partner" });
    selection = fields.Selection({
        selection: [
            ["item_1", "First Item"],
            ["item_2", "Second item"],
        ],
        model_name: "partner",
    });
    many2many_field = fields.Many2many({
        relation: "partner",
        comodel_name: "comodel.test",
    });
    _records = [];
    _views = {
        form: `
            <form>
                <field name="foo"/>
            </form>
        `,
        list: `<list><field name="foo"/></list>`,
        kanban: `
            <kanban>
                <templates>
                    <t t-name="card">
                        <field name="foo"/>
                    </t>
                </templates>
            </kanban>
        `,
        search: `<search/>`,
    };
}

onRpc("has_group", () => true);

class ResLang extends models.Model {
    name = fields.Char();
    code = fields.Char();
    active = fields.Boolean();

    get_installed() {
        return this._filter([["active", "!=", false]]).map((val) => [val.code, val.name]);
    }

    _records = [
        {
            name: "English (US)",
            code: "en_US",
            active: true,
        },
        {
            name: "French / Français",
            code: "fr_FR",
            active: false,
        },
    ];
}

defineModels([Partner, ResLang]);

defineActions([
    {
        id: 1,
        name: "Import Data",
        path: "import",
        tag: "import",
        target: "current",
        type: "ir.actions.client",
    },
    {
        id: 2,
        name: "Partner",
        res_model: "partner",
        view_mode: "list,kanban,form",
        views: [
            [false, "list"],
            [false, "kanban"],
            [false, "form"],
            [false, "search"],
        ],
    },
]);

onRpc("has_group", () => true);

let totalRows = 0;

async function executeImport(data, shouldWait = false) {
    const res = { ids: [] };
    const matching = data[1].filter((f) => f !== false);
    if (matching.length) {
        res.ids.push(1);
    } else {
        res.messages = [
            {
                type: "error",
                not_matching_error: true,
                message: "You must configure at least one field to import",
            },
        ];
    }
    if (data[3].limit + data[3].skip < totalRows) {
        res.nextrow = data[3].skip + data[3].limit;
    } else {
        res.nextrow = 0;
    }

    if (shouldWait) {
        // make sure the progress bar is shown
        await animationFrame();
    }

    return res;
}

function getFieldsTree() {
    const mappedFields = Object.entries(Partner._fields).map(([k, v]) => ({
        ...v,
        id: k,
        fields: [],
    }));
    return mappedFields.filter((e) => !["id", "__last_update"].includes(e.id));
}

function getMatches(headers) {
    // basic implementation for testing purposes which matches if the first line is the
    // name of a field, or corresponds to the string value of a field from Partner
    const matches = [];
    for (let header of headers) {
        if (header.includes(IMPORT_LANGUAGE_SEPARATOR)) {
            header = header.split(IMPORT_LANGUAGE_SEPARATOR)[0];
        }

        if (Partner._fields[header]) {
            matches.push([header]);
        }
        const fieldIndex = Object.values(Partner._fields).findIndex((e) => e.string === header);
        if (fieldIndex !== -1) {
            matches.push([Object.keys(Partner._fields)[fieldIndex]]);
        }
    }
    return Object.assign({}, matches);
}

async function parsePreview(opts, overrides = {}) {
    const fields = overrides.fields ?? getFieldsTree();
    const headers = overrides.headers ?? FAKE_PREVIEW_HEADERS;
    const data = overrides.data ?? FAKE_PREVIEW_DATA;
    const matches = overrides.matches ?? (opts.has_headers ? getMatches(headers) : null);
    const preview =
        overrides.preview ?? (opts.has_headers ? data : data.map((c, i) => [headers[i], ...c]));
    totalRows = overrides.rowCount ?? [...preview].sort((a, b) => b.length - a.length)[0].length;

    const languages = headers.map((val) =>
        opts.has_headers
            ? val.includes(IMPORT_LANGUAGE_SEPARATOR)
                ? val.split(IMPORT_LANGUAGE_SEPARATOR)[1]
                : false
            : false
    );

    const errorValues = ["#NULL!", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#N/A"];
    const error = preview.flat().find((cell) => errorValues.includes(cell));
    if (error) {
        return {
            preview: undefined,
            error: `Invalid cell value: ${error}`,
        };
    }

    return {
        advanced_mode: opts.advanced,
        batch: false,
        fields,
        num_rows: totalRows,
        header_types: false,
        headers: opts.has_headers ? headers : false,
        matches,
        options: {
            ...opts,
            sheet: opts.sheet.length ? opts.sheet : "Template",
            sheets: ["Template", "Template 2"],
        },
        preview,
        languages,
    };
}

// since executing a real import would be difficult, this method simply returns
// some error messages to help testing the UI
function executeFailingImport(field, isMultiline, field_path = "") {
    let moreInfo = [];
    if (Partner._fields[field].type === "selection") {
        moreInfo = Partner._fields[field].selection;
    }
    return {
        ids: false,
        messages: isMultiline
            ? [
                  {
                      field,
                      field_name: Partner._fields[field].string,
                      field_path,
                      message: "Invalid value",
                      moreInfo,
                      record: 0,
                      rows: { from: 0, to: 0 },
                      value: "Invalid value",
                      priority: "info",
                  },
                  {
                      field,
                      field_name: Partner._fields[field].string,
                      field_path,
                      message: "Duplicate value",
                      moreInfo,
                      record: 0,
                      rows: { from: 1, to: 1 },
                      priority: "error",
                  },
                  {
                      field,
                      field_name: Partner._fields[field].string,
                      field_path,
                      message: "Wrong values",
                      moreInfo,
                      record: 0,
                      rows: { from: 2, to: 3 },
                      priority: "warning",
                  },
                  {
                      field,
                      field_name: Partner._fields[field].string,
                      field_path,
                      message: "Bad value here",
                      moreInfo,
                      record: 0,
                      rows: { from: 4, to: 4 },
                      value: "Bad value",
                      priority: "warning",
                  },
                  {
                      field,
                      field_name: Partner._fields[field].string,
                      field_path,
                      message: "Duplicate value",
                      moreInfo,
                      record: 0,
                      rows: { from: 5, to: 5 },
                      priority: "error",
                  },
              ]
            : [
                  {
                      field,
                      field_name: Partner._fields[field].string,
                      field_path,
                      message: "Incorrect value",
                      moreInfo,
                      record: 0,
                      rows: { from: 0, to: 0 },
                  },
              ],
        name: ["Some invalid content", "Wrong content", "Bad content"],
        nextrow: 0,
    };
}

onRpc("partner", "get_import_templates", () => []);
onRpc("base_import.import", "parse_preview", ({ args }) => parsePreview(args[1]));
onRpc("base_import.import", "execute_import", ({ args }) => executeImport(args));
onRpc("base_import.import", "create", () => 11);
onRpc("base_import.import", "get_fields", () => Partner._fields);

before(() => {
    mockService("http", {
        async post(route, params) {
            return JSON.stringify([
                {
                    id: 10,
                    name: params.ufile[0].name,
                    mimetype: "text/plain",
                },
            ]);
        },
    });
});

describe("Import view", () => {
    test.tags("desktop");
    test("UI before file upload", async () => {
        const templateURL = "/myTemplateURL.xlsx";
        const secondTemplateURL = "/mySecondTemplateURL.xlsx";

        redirect("/odoo/action-2");

        onRpc("partner", "get_import_templates", ({ route }) => {
            expect.step(route);
            return [
                { label: "Some Import Template", template: templateURL },
                { label: "Another Import Template", template: secondTemplateURL },
            ];
        });
        onRpc("base_import.import", "create", ({ route }) => expect.step(route));
        await mountWebClient();
        await getService("action").doAction(1);
        await animationFrame(); // pushState is debounced
        expect.verifySteps([
            "/web/dataset/call_kw/partner/get_import_templates",
            "/web/dataset/call_kw/base_import.import/create",
        ]);
        expect(location.href).toBe("https://www.hoot.test/odoo/action-2/import");
        expect(".o_import_action").toHaveCount(1);
        expect(".o_nocontent_help > div").toHaveCount(2);
        expect(".o_nocontent_help > div:first").toHaveText("Some Import Template");
        expect(".o_nocontent_help > div:first a").toHaveProperty(
            "href",
            "https://www.hoot.test" + templateURL
        );
        expect(".o_nocontent_help > div:last").toHaveText("Another Import Template");
        expect(".o_nocontent_help > div:last a").toHaveProperty(
            "href",
            "https://www.hoot.test" + secondTemplateURL
        );
        expect(".o_control_panel button").toHaveCount(1);
    });

    test("open import directlty from URL", async () => {
        const templateURL = "/myTemplateURL.xlsx";

        redirect("/odoo/action-2/import");

        onRpc("partner", "get_import_templates", ({ route }) => {
            expect.step(route);
            return [{ label: "Some Import Template", template: templateURL }];
        });
        onRpc("base_import.import", "create", ({ route }) => expect.step(route));
        await mountWebClient();
        await animationFrame(); // pushState is debounced
        expect.verifySteps([
            "/web/dataset/call_kw/partner/get_import_templates",
            "/web/dataset/call_kw/base_import.import/create",
        ]);
        expect(location.href).toBe("https://www.hoot.test/odoo/action-2/import");
        expect(".o_import_action").toHaveCount(1);
    });

    test("import a file with multiple sheets", async () => {
        mockService("http", {
            post(route, params) {
                expect.step(route);
                expect(params.ufile[0].name).toBe("fake_file.xlsx");
                return super.post(route, params);
            },
        });

        onRpc("partner", "get_import_templates", ({ route }) => expect.step(route));
        onRpc("base_import.import", "parse_preview", ({ route }) => expect.step(route));
        onRpc("base_import.import", "create", ({ route }) => expect.step(route));

        redirect("/odoo/action-2");
        await mountWebClient();
        await getService("action").doAction(1);
        expect.verifySteps([
            "/web/dataset/call_kw/partner/get_import_templates",
            "/web/dataset/call_kw/base_import.import/create",
        ]);
        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xlsx", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        expect.verifySteps([
            "/base_import/set_file",
            "/web/dataset/call_kw/base_import.import/parse_preview",
        ]);
        expect(".o_import_action .o_import_data_sidepanel").toHaveCount(1);
        expect(".o_import_action .o_import_data_content").toHaveCount(1);
        expect(".o_last_breadcrumb_item").toHaveText("Import fake_file.xlsx", {
            message: "filename is shown in breadcrumb",
        });
        expect(".o_import_data_sidepanel [name=o_import_sheet]").toHaveValue("Template");

        expect(".o_import_data_content tbody > tr").toHaveCount(3, {
            message: "recognized values are displayed in the view",
        });
        expect(
            ".o_import_data_content tr:eq(1) .o_import_file_column_cell > span:eq(0)"
        ).toHaveText("Foo");
        expect(
            ".o_import_data_content tr:eq(1) .o_import_file_column_cell > span:eq(1)"
        ).toHaveText("Acme Corporation");
        expect(
            ".o_import_data_content tr:eq(1) .o_import_file_column_cell > span:eq(1)"
        ).toHaveAttribute(
            "data-tooltip-info",
            '{"lines":["Acme Corporation","Azure Interior","Brandon Freeman"]}'
        );
        expect(".o_import_data_content tbody td:nth-child(3) .alert-info").toHaveCount(0);

        // Select a field already selected for another column
        await contains(".o_import_data_content .o_select_menu").selectDropdownItem("Display name");
        expect(".o_import_data_content tbody td:nth-child(3) .alert-info").toHaveCount(2);
        expect(".o_import_data_content tbody td:nth-child(3) .alert-info").toHaveText(
            "This column will be concatenated in field Display name"
        );

        // Preview the second sheet
        await contains(".o_import_data_sidepanel [name=o_import_sheet]").select("Template 2");
        expect.verifySteps(["/web/dataset/call_kw/base_import.import/parse_preview"]);
        expect(".o_import_data_sidepanel [name=o_import_sheet]").toHaveValue("Template 2");
        expect(".o_import_data_content tbody td:nth-child(3) .alert-info").toHaveCount(0);
    });

    test("preview error on loading second sheet", async () => {
        mockService("http", {
            post(route, params) {
                expect.step(route);
                expect(params.ufile[0].name).toBe("fake_file.xlsx");
                return super.post(route, params);
            },
        });

        let currentSheet = "Template"; // Track the current sheet being parsed-
        onRpc("partner", "get_import_templates", ({ route }) => expect.step(route));
        onRpc("base_import.import", "parse_preview", ({ route, args }) => {
            expect.step(route);

            // Determine preview data based on the selected sheet
            const fakePreviewData = [...FAKE_PREVIEW_DATA];
            if (currentSheet !== "Template") {
                fakePreviewData[2] = ["Display name", "#N/A"];
            }

            return parsePreview(args[1], {
                data: fakePreviewData,
            });
        });
        onRpc("base_import.import", "create", ({ route }) => expect.step(route));
        redirect("/odoo/action-2");
        await mountWebClient();
        await getService("action").doAction(1);
        expect.verifySteps([
            "/web/dataset/call_kw/partner/get_import_templates",
            "/web/dataset/call_kw/base_import.import/create",
        ]);

        // Simulate uploading a file
        const file = new File(["fake_file"], "fake_file.xlsx", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        expect.verifySteps([
            "/base_import/set_file",
            "/web/dataset/call_kw/base_import.import/parse_preview",
        ]);

        // Check the initial state after parsing the first sheet
        expect(".o_import_action .o_import_data_sidepanel").toHaveCount(1);
        expect(".o_import_action .o_import_data_content").toHaveCount(1);

        // Change to the second sheet
        currentSheet = "Template 2"; // Update the current sheet
        await contains(".o_import_data_sidepanel [name=o_import_sheet]").select(currentSheet);
        expect.verifySteps(["/web/dataset/call_kw/base_import.import/parse_preview"]);

        // Verify the error for second sheet preview
        expect(".o_import_data_content p:first").toHaveText(
            'Import preview failed due to: " Invalid cell value: #N/A ".'
        );
    });

    test("default import options are correctly", async () => {
        onRpc("base_import.import", "execute_import", ({ args }) => {
            expect.step("execute_import");
            expect(args[3]).toEqual({
                advanced: true,
                date_format: "",
                datetime_format: "",
                encoding: "",
                fallback_values: {},
                files_batch_max_size: 10 * 1024 * 1024,
                float_decimal_separator: ".",
                float_thousand_separator: ",",
                has_headers: true,
                import_set_empty_fields: [],
                import_skip_records: [],
                keep_matches: false,
                limit: 2000,
                name_create_enabled_fields: {},
                quoting: '"',
                separator: "",
                sheet: "Template",
                sheets: ["Template", "Template 2"],
                skip: 0,
                tracking_disable: true,
            });
        });

        await mountWebClient();
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xls", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        await contains(".o_control_panel_main_buttons button:first-child").click();
        expect.verifySteps(["execute_import"]);
    });

    test(`import a CSV file with one sheet`, async () => {
        mockService("http", {
            post(route, params) {
                expect.step(route);
                expect(params.ufile[0].name).toBe("fake_file.csv");
                return super.post(route, params);
            },
        });

        await mountWebClient();
        await getService("action").doAction(1);
        await animationFrame();

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.csv", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        expect.verifySteps(["/base_import/set_file"]);
        expect(`.o_import_data_sidepanel .o_import_formatting`).toHaveCount(1);
        expect(`.o_import_action .o_import_data_content`).toHaveCount(1);
    });

    test.tags("desktop");
    test("drag-and-drop file support", async () => {
        onRpc("has_group", () => true);
        mockService("http", {
            post(route, params) {
                expect.step(route);
                expect(params.ufile[0].name).toBe("fake_file.csv");
                return super.post(route, params);
            },
        });
        mockService("notification", {
            add: (message) => {
                expect.step(message);
                return () => {};
            },
        });
        mockService("action", {
            doAction(action) {
                expect.step("action");
                if (action !== 1) {
                    expect(action).toEqual(
                        {
                            type: "ir.actions.act_window",
                            name: "Imported records",
                            path: "imported-records",
                            res_model: "partner",
                            view_mode: "list,kanban,form",
                            views: [
                                [false, "list"],
                                [false, "kanban"],
                                [false, "form"],
                                [false, "search"],
                            ],
                            domain: [["id", "in", [1]]],
                            context: {},
                            target: "current",
                        },
                        {
                            message:
                                "The views and views_mode come from the previous action (action-2)",
                        }
                    );
                }
                return super.doAction(...arguments);
            },
        });
        onRpc("base_import.import", "execute_import", ({ route }) => {
            expect.step(route);
        });
        redirect("/odoo/action-2");
        await mountWebClient();
        await getService("action").doAction(1);
        expect.verifySteps(["action"]);
        queryOne(".o_nocontent_help").draggable = true;
        const file = new File(["fake_file"], "fake_file.csv", {
            type: "text/plain",
        });
        const { moveTo, drop } = await drag(".o_nocontent_help", { files: [file] });
        await moveTo(".o_import_action");
        await animationFrame();
        await drop(".o-Dropzone");
        await animationFrame();
        expect(".o_import_action .o_import_data_content").toHaveCount(1);
        expect.verifySteps(["/base_import/set_file"]);
        await contains(".o_control_panel_main_buttons button:first").click();
        expect.verifySteps(["/web/dataset/call_kw/base_import.import/execute_import"]);
        await contains(".o_control_panel_main_buttons button:first").click();
        expect.verifySteps([
            "/web/dataset/call_kw/base_import.import/execute_import",
            "1 records successfully imported",
            "action",
        ]);
        expect(".o_list_view").toHaveCount(1);
        expect(location.href).toBe(
            "https://www.hoot.test/odoo/action-2/import/imported-records"
        );
    });

    test("context is forwarded to the imported records view", async () => {
        mockService("action", {
            doAction(action) {
                if (action && action.name === "Imported records") {
                    expect.step("open_imported_records");
                    expect(action.context).toEqual({ default_move_type: "out_invoice" });
                }
                return super.doAction(...arguments);
            },
        });

        await mountWebClient();
        await getService("action").doAction({
            name: "Import Data",
            tag: "import",
            target: "current",
            type: "ir.actions.client",
            params: {
                active_model: "partner",
                context: { default_move_type: "out_invoice" },
            },
        });

        const file = new File(["fake_file"], "fake_file.csv", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        await contains(".o_import_data_content .o_select_menu").selectDropdownItem("Display name");
        await contains(".o_control_panel_main_buttons button:first-child").click();
        await animationFrame();
        await contains(".o_control_panel_main_buttons button:first-child").click();
        expect.verifySteps(["open_imported_records"]);
    });

    test("import a CSV file with uppercase extension", async () => {
        mockService("http", {
            post(route, params) {
                expect.step(route);
                expect(params.ufile[0].name).toBe("fake_file.CSV");
                return super.post(route, params);
            },
        });

        await mountWebClient();
        await getService("action").doAction(1);
        await animationFrame();

        const file = new File(["fake_file"], "fake_file.CSV", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        expect.verifySteps(["/base_import/set_file"]);
        // Check formatting options appear
        expect(".o_import_data_sidepanel .o_import_formatting").toHaveCount(1);
    });

    test("execute import with option 'use first row as headers'", async () => {
        mockService("notification", {
            add: (message) => {
                expect.step(message);
                return () => {};
            },
        });

        redirect("/odoo/action-2");
        await mountWebClient();
        onRpc("base_import.import", "parse_preview", ({ route }) => {
            expect.step(route);
        });
        onRpc("base_import.import", "execute_import", ({ route }) => {
            expect.step(route);
        });
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xls", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        await animationFrame();
        expect(".o_import_data_sidepanel input[type=checkbox]:first").toBeChecked();
        expect.verifySteps(["/web/dataset/call_kw/base_import.import/parse_preview"]);
        expect(
            ".o_import_data_content tr:eq(1) .o_import_file_column_cell > span:eq(0)"
        ).toHaveText("Foo", {
            message: "first row is used as column title",
        });
        expect(".o_import_data_content .o_select_menu:first").toHaveText("Foo", {
            message:
                "as the column header could match with a database field, it is selected by default",
        });

        await contains(".o_import_data_sidepanel input[type=checkbox]").click();
        expect.verifySteps(["/web/dataset/call_kw/base_import.import/parse_preview"]);
        expect(
            ".o_import_data_content tr:eq(1) .o_import_file_column_cell > span:eq(0)"
        ).toHaveText("Foo, Acme Corporation, Azure Interior, Brandon Freeman");
        expect(".o_import_data_content .o_select_menu").toHaveText("To import, select a field...", {
            message: "as the column couldn't match with the database, user must make a choice",
        });

        await contains(".o_control_panel_main_buttons button:first-child").click();
        expect(".o_notification_body").toHaveCount(0, {
            message: "should not display a notification",
        });
        expect.verifySteps(["/web/dataset/call_kw/base_import.import/execute_import"]);
        expect(".o_import_data_content .alert-info").toHaveCount(1);
        expect(".o_import_data_content .alert-danger").toHaveCount(1);
        expect(".o_import_data_content .alert-danger").toHaveText(
            "You must configure at least one field to import"
        );

        await contains(".o_import_data_content .o_select_menu").selectDropdownItem("Display name");
        if (isSmall()) {
            await contains(
                ".o_control_panel_main_buttons button.o-control-panel-adaptive-dropdown"
            ).click();
            await contains(".o-dropdown--menu button:visible").click();
        } else {
            await contains(".o_control_panel_main_buttons button:nth-child(2)").click();
        }
        expect.verifySteps([
            "/web/dataset/call_kw/base_import.import/execute_import",
            "1 records successfully imported",
        ]);
    });

    test("import data that don't match (selection)", async () => {
        Partner._fields.selection.required = true;
        let shouldFail = true;

        await mountWebClient();
        onRpc("base_import.import", "execute_import", ({ args }) => {
            if (shouldFail) {
                shouldFail = false;
                return executeFailingImport(args[1][0]);
            }
            expect(args[3].fallback_values).toEqual(
                {
                    selection: {
                        fallback_value: "item_2",
                        field_model: "partner",
                        field_type: "selection",
                    },
                },
                { message: "selected fallback value has been given to the request" }
            );
        });
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xlsx", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        // For this test, we force the display of an error message if this field is set
        await contains(".o_import_data_content .o_select_menu").selectDropdownItem("Selection");
        if (isSmall()) {
            await contains(
                ".o_control_panel_main_buttons button.o-control-panel-adaptive-dropdown"
            ).click();
            await contains(".o-dropdown--menu button:visible").click();
        } else {
            await contains(".o_control_panel_main_buttons button:nth-child(2)").click();
        }
        await animationFrame();
        expect(".o_notification_fade").toHaveText("Import failed: see errors below", {
            message: "a notification is shown if the import was blocked",
        });
        expect(".o_import_report p").toHaveText("Incorrect value", {
            message: "the message is displayed in the view",
        });
        expect(".o_import_field_selection").toHaveCount(1, {
            message: "an action can be set when the column cannot match a field",
        });
        expect(".o_import_field_selection select").toHaveText(
            "Prevent import\nSet to: First Item\nSet to: Second item",
            { message: "'skip' option is not available, since the field is required" }
        );
        expect(".o_import_field_selection select option:selected").toHaveText("Prevent import", {
            message: "prevent option is selected by default",
        });
        contains(".o_import_field_selection select").select("item_2");
        await contains(".o_control_panel_main_buttons button:first-child").click();
        expect(".o_import_data_content .alert-info").toHaveText("Everything seems valid.", {
            message: "import is now successful",
        });
        expect(".o_import_field_selection").toHaveCount(1, {
            message:
                "options are still present to change the action to do when the column don't match",
        });
    });

    test("import data that don't match (boolean)", async () => {
        let shouldFail = true;

        await mountWebClient();
        onRpc("base_import.import", "execute_import", ({ args }) => {
            if (shouldFail) {
                shouldFail = false;
                return executeFailingImport(args[1][0]);
            }
            expect(args[3].fallback_values).toEqual(
                {
                    bar: {
                        fallback_value: "false",
                        field_model: "partner",
                        field_type: "boolean",
                    },
                },
                { message: "selected fallback value has been given to the request" }
            );
        });
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xlsx", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        // For this test, we force the display of an error message if this field is set
        await contains(".o_import_data_content .o_select_menu").selectDropdownItem("Bar");
        if (isSmall()) {
            await contains(
                ".o_control_panel_main_buttons button.o-control-panel-adaptive-dropdown"
            ).click();
            await contains(".o-dropdown--menu button:visible").click();
        } else {
            await contains(".o_control_panel_main_buttons button:nth-child(2)").click();
        }
        await animationFrame();
        expect(".o_notification_fade").toHaveText("Import failed: see errors below", {
            message: "a notification is shown if the import was blocked",
        });
        expect(".o_import_field_boolean select").toHaveText(
            "Prevent import\nSet to: False\nSet to: True\nSkip record"
        );
        contains(".o_import_field_boolean select").select("false");
        await contains(".o_control_panel_main_buttons button:first-child").click();
        expect(".o_import_data_content .alert-info").toHaveText("Everything seems valid.");
    });

    test("import data that don't match (many2many)", async () => {
        let executeCount = 0;

        await mountWebClient();
        onRpc("base_import.import", "execute_import", ({ args }) => {
            expect.step("execute_import");
            executeCount++;
            if (executeCount === 1) {
                return executeFailingImport(args[1][0]);
            }
            if (executeCount === 2) {
                expect(args[3].name_create_enabled_fields).toEqual(
                    {
                        many2many_field: true,
                    },
                    { message: "selected fallback value has been given to the request" }
                );
            } else {
                expect(args[3].name_create_enabled_fields).toEqual(
                    {},
                    { message: "selected fallback value has been given to the request" }
                );
                expect(args[3].import_skip_records).toEqual(["many2many_field"], {
                    message: "selected fallback value has been given to the request",
                });
            }
        });
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xlsx", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        // For this test, we force the display of an error message if this field is set
        await contains(".o_import_data_content .o_select_menu").selectDropdownItem("Many2Many");
        await contains(".o_control_panel_main_buttons button:first-child").click();
        expect.verifySteps(["execute_import"]);
        await animationFrame();
        expect(".o_notification_fade").toHaveText("Import failed: see errors below", {
            message: "a notification is shown if the import was blocked",
        });
        expect(".o_import_field_many2many select").toHaveText(
            "Prevent import\nSet value as empty\nSkip record\nCreate new values"
        );
        await contains(".o_import_field_many2many select").select("name_create_enabled_fields");
        await contains(".o_control_panel_main_buttons button:first-child").click();
        expect.verifySteps(["execute_import"]);
        expect(".o_import_data_content .alert-info:first").toHaveText("Everything seems valid.", {
            message: "import is now successful",
        });
        await contains(".o_import_field_many2many select").select("import_skip_records");
        if (isSmall()) {
            await contains(
                ".o_control_panel_main_buttons button.o-control-panel-adaptive-dropdown"
            ).click();
            await contains(".o-dropdown--menu button:visible").click();
        } else {
            await contains(".o_control_panel_main_buttons button:nth-child(2)").click();
        }
        expect.verifySteps(["execute_import"]);
        expect(".o_import_data_content .alert-info:first").toHaveText("Everything seems valid.", {
            message: "import is still successful",
        });
    });

    test("import messages are grouped and sorted", async () => {
        mockService("http", () => ({
            post(route, params) {
                const file = {
                    id: 10,
                    name: params.ufile[0].name,
                    mimetype: "text/plain",
                };
                return JSON.stringify([file]);
            },
        }));

        await mountWebClient();
        onRpc("base_import.import", "execute_import", ({ args }) =>
            executeFailingImport(args[1][0], true)
        );
        onRpc("base_import.import", "get_fields", () => {
            expect.step("base_import.import/get_fields");
            return Partner._fields;
        });
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xlsx", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        await contains(".o_control_panel_main_buttons button:nth-child(1)").click();
        await animationFrame();
        expect(".o_notification_fade").toHaveText("Import failed: see errors below", {
            message: "a notification is shown if the import was blocked",
        });
        // Check that errors have been sorted and grouped
        expect(".o_import_report p").toHaveText("Multiple errors occurred in field Foo:");
        expect(".o_import_report li:first-child").toHaveText("Duplicate value at multiple rows");
        expect(".o_import_report li:nth-child(2)").toHaveText("Wrong values at multiple rows");
        expect(".o_import_report li:nth-child(3)").toHaveText("Bad value at row 5");
        expect(".o_import_report li").toHaveCount(3, {
            message: "only 3 errors are visible by default",
        });
        expect(".o_import_report_count").toHaveText("1 more");

        await contains(".o_import_report_count").click();
        expect(".o_import_report_count + li").toHaveText(
            "Invalid value at row 1 (Some invalid content)"
        );
    });

    test("test import in batches", async () => {
        serverState.debug = "1";
        let executeImportCount = 0;

        patchWithCleanup(ImportAction.prototype, {
            get isBatched() {
                // make sure the UI displays the batched import options
                return true;
            },
        });

        await mountWebClient();
        onRpc("base_import.import", "execute_import", ({ args }) => {
            expect(args[1]).toEqual(["foo", "bar", "display_name"], {
                message: "param contains the list of matching fields",
            });
            expect(args[2]).toEqual(["foo", "bar", "display name"], {
                message: "param contains the list of associated columns",
            });
            expect(args[3].limit).toBe(1, {
                message: "limit option is equal to the value set in the view",
            });
            expect(args[3].skip).toBe(executeImportCount * args[3].limit, {
                message: "skip option increments at each import",
            });
            executeImportCount++;
        });
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xls", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        expect("input#o_import_batch_limit").toHaveValue(2000);

        await contains("input#o_import_batch_limit").edit(1);
        await contains(".o_control_panel_main_buttons button:first").click();
        expect(".o_import_data_content .alert-info").toHaveText("Everything seems valid.", {
            message: "a message is shown if the import test was successfull",
        });
        expect(executeImportCount).toBe(3, { message: "execute_import was called 3 times" });
    });

    test("execute and pause import in batches", async () => {
        serverState.debug = "1";
        patchWithCleanup(ImportAction.prototype, {
            get isBatched() {
                // make sure the UI displays the batched import options
                return true;
            },
        });

        patchWithCleanup(ImportBlockUI.prototype, {
            setup() {
                super.setup();
                if (this.props.message === "Importing") {
                    expect.step("Block UI received the right text");
                }
            },
        });

        patchWithCleanup(ImportDataProgress.prototype, {
            setup() {
                super.setup();
                useEffect(() => {
                    if (this.props.importProgress.step === 1) {
                        // Trigger a pause at this step to resume later from the view
                        expect.step("pause triggered during step 2");
                        this.interrupt();
                    }
                });

                expect(this.props.totalSteps).toBe(3, {
                    message: "progress bar receives the number of steps",
                });
                expect(this.props.importProgress).toEqual(
                    {
                        value: 0,
                        step: 1,
                        totalSteps: 3,
                    },
                    { message: "progress status has been given to the progress bar" }
                );
            },
        });

        await mountWebClient();
        onRpc("base_import.import", "execute_import", ({ args }) => executeImport(args, true));
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xls", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        await contains("input#o_import_batch_limit").edit(1);
        if (isSmall()) {
            await contains(
                ".o_control_panel_main_buttons button.o-control-panel-adaptive-dropdown"
            ).click();
            await contains(".o-dropdown--menu button:visible").click();
        } else {
            await contains(".o_control_panel_main_buttons button:nth-child(2)").click();
        }
        // Since a animationFrame is added to each batch, we must wait twice before the end of the second batch
        await animationFrame();
        await animationFrame();
        expect.verifySteps(["Block UI received the right text", "pause triggered during step 2"]);
        expect(".o_import_data_content div .alert-warning").toHaveCount(1, {
            message: "a message is shown to indicate the user to resume from the third row",
        });
        expect(".o_import_data_content .alert-warning b:first-child").toHaveText(
            "Click 'Resume' to proceed with the import, resuming at line 2.",
            { message: "a message is shown to indicate the user to resume from the third row" }
        );
        expect(".o_control_panel_main_buttons button:nth-child(2)").toHaveText("Resume", {
            message: "button contains the right text",
        });
        expect(".o_notification_body").toHaveText("1 records successfully imported", {
            message: "display a notification with the quantity of imported values",
        });
    });

    test("test and pause import in batches", async () => {
        serverState.debug = "1";
        patchWithCleanup(ImportAction.prototype, {
            get isBatched() {
                // make sure the UI displays the batched import options
                return true;
            },
        });

        patchWithCleanup(ImportBlockUI.prototype, {
            setup() {
                super.setup();
                if (this.props.message === "Testing") {
                    expect.step("Block UI received the right text");
                }
            },
        });

        patchWithCleanup(ImportDataProgress.prototype, {
            setup() {
                super.setup();
                useEffect(() => {
                    if (this.props.importProgress.step === 1) {
                        // Trigger a pause at this step to resume later from the view
                        expect.step("pause triggered during step 2");
                        this.interrupt();
                    }
                });

                expect(this.props.totalSteps).toBe(3, {
                    message: "progress bar receives the number of steps",
                });
                expect(this.props.importProgress).toEqual(
                    {
                        value: 0,
                        step: 1,
                        totalSteps: 3,
                    },
                    { message: "progress status has been given to the progress bar" }
                );
            },
        });

        await mountWebClient();
        onRpc("base_import.import", "execute_import", ({ args }) => executeImport(args, true));
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xls", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        await contains("input#o_import_batch_limit").edit(1);
        await contains(".o_control_panel_main_buttons button:first").click();
        // Since an animationFrame is added to each batch, we must wait twice before the end of the second batch
        await animationFrame();
        await animationFrame();
        expect.verifySteps(["Block UI received the right text", "pause triggered during step 2"]);
        expect(".o_import_data_content .alert-info").toHaveText("Everything seems valid.");
        expect(".o_control_panel_main_buttons button:first").toHaveText("Import");
    });

    test("execute import in batches until completion", async () => {
        serverState.debug = "1";
        patchWithCleanup(ImportAction.prototype, {
            get isBatched() {
                // make sure the UI displays the batched import options
                return true;
            },
        });

        mockService("notification", {
            add: (message) => {
                expect.step(message);
                return () => {};
            },
        });

        mockService("action", {
            doAction(action) {
                if (
                    action &&
                    action.res_model === "partner" &&
                    action.name === "Imported records"
                ) {
                    expect.step("open_imported_records");
                    return Promise.resolve(true);
                }
                return super.doAction(...arguments);
            },
        });

        redirect("/odoo/action-2");
        await mountWebClient();
        onRpc("base_import.import", "execute_import", ({ args }) => executeImport(args, true));
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xls", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();

        // Set batch limit to 1. Total rows is 3. This will trigger 3 batches.
        await contains("input#o_import_batch_limit").edit(1);

        if (isSmall()) {
            await contains(
                ".o_control_panel_main_buttons button.o-control-panel-adaptive-dropdown"
            ).click();
            await contains(".o-dropdown--menu button:contains('Import')").click();
        } else {
            await contains(".o_control_panel_main_buttons button:contains('Import')").click();
        }

        // Wait for the 3 batches to complete. Each batch waits for 1 animation frame in the mock.
        for (let i = 0; i < 3; i++) {
            await animationFrame();
        }

        expect.verifySteps(["3 records successfully imported", "open_imported_records"]);
        expect(".o_import_data_content .alert-warning").toHaveCount(0, {
            message: "Resume message should not be shown after successful full import",
        });
    });

    test("relational fields correctly mapped on preview", async () => {
        await mountWebClient();
        onRpc("base_import.import", "parse_preview", ({ args }) =>
            parsePreview(args[1], {
                fields: [
                    { id: "id", name: "id", string: "External ID", fields: [], type: "id" },
                    {
                        id: "display_name",
                        name: "display_name",
                        string: "Display Name",
                        fields: [],
                        type: "id",
                    },
                    {
                        id: "many2many_field",
                        name: "many2many_field",
                        string: "Many2Many",
                        fields: [
                            {
                                id: "id",
                                name: "id",
                                string: "External ID",
                                fields: [],
                                type: "id",
                            },
                        ],
                        type: "id",
                    },
                ],
                headers: ["id", "display_name", "many2many_field/id"],
                rowCount: 5,
                matches: {
                    0: ["id"],
                    1: ["display_name"],
                    2: ["many2many_field", "id"],
                },
                preview: [
                    ["0", "1", "2"],
                    ["Name 1", "Name 2", "Name 3"],
                    ["", "1", "2"],
                ],
            })
        );
        onRpc("base_import.import", "execute_import", ({ args }) => {
            expect.step("execute_import");
            expect(args[1]).toEqual(["id", "display_name", "many2many_field/id"]);
            expect(args[2]).toEqual(["id", "display_name", "many2many_field/id"]);
        });
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xls", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();

        expect("tr:nth-child(3) .o_import_file_column_cell span.text-truncate").toHaveText(
            "many2many_field/id",
            { message: "The third row should be the relational field" }
        );

        expect("tr:nth-child(3) .o_select_menu_toggler").toHaveText("Many2Many / External ID", {
            message:
                "The relational field should be selected by default and the name should be the full path.",
        });

        await contains(".o_control_panel_main_buttons button:first-child").click();
        expect.verifySteps(["execute_import"]);
    });

    test("batch import relational fields", async () => {
        serverState.debug = "1";
        let executeImportCount = 0;

        patchWithCleanup(ImportAction.prototype, {
            get isBatched() {
                // Make sure the UI displays the batched import options
                return true;
            },
        });

        await mountWebClient();
        onRpc("base_import.import", "parse_preview", ({ args }) =>
            // Parse a file where all rows besides the first are used for relational data
            parsePreview(args[1], {
                fields: [
                    { id: "id", name: "id", string: "External ID", fields: [], type: "id" },
                    {
                        id: "display_name",
                        name: "display_name",
                        string: "Display Name",
                        fields: [],
                        type: "id",
                    },
                    {
                        id: "many2many_field",
                        name: "many2many_field",
                        string: "Many2Many",
                        fields: [
                            {
                                id: "id",
                                name: "id",
                                string: "External ID",
                                fields: [],
                                type: "id",
                            },
                        ],
                        type: "id",
                    },
                ],
                headers: ["id", "display_name", "many2many_field/id"],
                rowCount: 6,
                matches: {
                    0: ["id"],
                    1: ["display_name"],
                    2: ["many2many_field", "id"],
                },
                preview: [["1"], ["Record Name"], ["1", "2", "3", "4", "5"]],
            })
        );
        onRpc("base_import.import", "execute_import", async ({ args }) => {
            ++executeImportCount;
            const res = await executeImport(args);
            // Import batch limit doesn't apply to relational fields, so set `nextrow`
            // to 0 to indicate all rows were imported on first call
            res.nextrow = 0;
            return res;
        });
        await getService("action").doAction(1);

        const file = new File(["fake_file"], "fake_file.xlsx", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();

        // Set batch limit to 1
        await contains("input#o_import_batch_limit").edit(1);

        await contains(".o_control_panel_main_buttons button:first-child").click();
        expect(".o_import_data_content .alert-info").toHaveText("Everything seems valid.", {
            message: "A message should indicate the import test was successful",
        });
        expect(executeImportCount).toBe(1, { message: "Execute import should finish in 1 step" });
    });

    test("import errors with relational fields", async () => {
        await mountWebClient();
        onRpc("base_import.import", "parse_preview", ({ args }) =>
            parsePreview(args[1], {
                fields: [
                    { id: "id", name: "id", string: "External ID", fields: [], type: "id" },
                    {
                        id: "display_name",
                        name: "display_name",
                        string: "Display Name",
                        fields: [],
                        type: "id",
                    },
                    {
                        id: "many2many_field",
                        name: "many2many_field",
                        string: "Many2Many",
                        fields: [
                            {
                                id: "id",
                                name: "id",
                                string: "External ID",
                                fields: [],
                                type: "id",
                            },
                        ],
                        type: "id",
                    },
                ],
                headers: ["id", "display_name", "many2many_field/id"],
                rowCount: 5,
                matches: {
                    0: ["id"],
                    1: ["display_name"],
                    2: ["many2many_field", "id"],
                },
                preview: [
                    ["0", "1", "2"],
                    ["Name 1", "Name 2", "Name 3"],
                    ["", "1", "2"],
                ],
            })
        );
        onRpc("base_import.import", "execute_import", ({ args }) =>
            executeFailingImport(args[1][0], true, ["many2many_field", "id"])
        );
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xlsx", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        // For this test, we force the display of an error message if this field is set
        await contains(".o_import_data_content .o_select_menu").selectDropdownItem("Many2Many");
        if (isSmall()) {
            await contains(
                ".o_control_panel_main_buttons button.o-control-panel-adaptive-dropdown"
            ).click();
            await contains(".o-dropdown--menu button:visible").click();
        } else {
            await contains(".o_control_panel_main_buttons button:nth-child(2)").click();
        }

        await animationFrame();
        expect(".o_notification_fade").toHaveText("Import failed: see errors below", {
            message: "a notification is shown if the import was blocked",
        });

        expect("tr:nth-child(3) .o_import_file_column_cell span.text-truncate").toHaveText(
            "many2many_field/id",
            { message: "The third row should be the relational field" }
        );

        expect("tr:nth-child(3) .o_select_menu_toggler").toHaveText("Many2Many / External ID", {
            message: "The relational field is properly mapped",
        });

        expect("tr:nth-child(3) .o_import_report.alert").toHaveCount(1, {
            message: "The relational field should have error messages on his row",
        });

        expect("tr:nth-child(3) .o_import_report.alert p b").toHaveText("Many2Many / External ID", {
            message: "The error should contain the full path of the relational field",
        });
    });

    test("date format should be converted to strftime", async () => {
        redirect("/odoo/action-2");
        await mountWebClient();
        onRpc("base_import.import", "parse_preview", ({ args }) => {
            expect.step("parse_preview");
            return parsePreview(args[1]);
        });
        onRpc("base_import.import", "execute_import", ({ args }) => {
            expect.step("execute_import");
            expect(args[3].date_format).toBe("%Y%m%d", {
                message: "date is converted to strftime as expected during the import",
            });
        });
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.csv", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        await contains(".o_import_date_format#date_format-5").edit("YYYYMMDD");

        if (isSmall()) {
            await contains(
                ".o_control_panel_main_buttons button.o-control-panel-adaptive-dropdown"
            ).click();
            await contains(".o-dropdown--menu button:visible").click();
        } else {
            await contains(".o_control_panel_main_buttons button:contains(Import):eq(0)").click();
        }
        expect.verifySteps(["parse_preview", "execute_import"]);
        await waitFor(".o_list_view");
    });

    test("active_model in params is the main model", async () => {
        class Team extends models.Model {
            name = fields.Char();
            _records = [];
        }
        defineModels([Team]);

        const templateURL = "/myTemplateURL.xlsx";
        onRpc("team", "get_import_templates", ({ route }) => {
            expect.step(route);
            return [{ label: "Some Import Template", template: templateURL }];
        });
        onRpc("base_import.import", "create", ({ route }) => expect.step(route));

        await mountWebClient();
        await getService("action").doAction({
            name: "Import Teams",
            tag: "import",
            type: "ir.actions.client",
            params: {
                active_model: "team",
            },
        });

        expect(".o_import_action").toHaveCount(1);
        expect(".o_nocontent_help a:first").toHaveText("Some Import Template");
        expect(".o_nocontent_help a:first").toHaveProperty(
            "href",
            "https://www.hoot.test" + templateURL
        );
        expect(".o_control_panel button:visible").toHaveCount(1);
        expect.verifySteps([
            "/web/dataset/call_kw/team/get_import_templates",
            "/web/dataset/call_kw/base_import.import/create",
        ]);

        await runAllTimers(); // wait for router pushState
        expect(location.href).toBe("https://www.hoot.test/odoo/import?active_model=team");
    });

    test("model in params is the main model (retrocompatibility)", async () => {
        class Team extends models.Model {
            name = fields.Char();
            _records = [];
        }
        defineModels([Team]);

        const templateURL = "/myTemplateURL.xlsx";
        onRpc("team", "get_import_templates", ({ route }) => {
            expect.step(route);
            return [{ label: "Some Import Template", template: templateURL }];
        });
        onRpc("base_import.import", "create", ({ route }) => expect.step(route));

        await mountWebClient();
        await getService("action").doAction({
            name: "Import Teams",
            tag: "import",
            type: "ir.actions.client",
            params: {
                model: "team",
            },
        });

        expect(".o_import_action").toHaveCount(1);
        expect(".o_nocontent_help a:first").toHaveText("Some Import Template");
        expect(".o_nocontent_help a:first").toHaveProperty(
            "href",
            "https://www.hoot.test" + templateURL
        );
        expect(".o_control_panel button:visible").toHaveCount(1);
        expect.verifySteps([
            "/web/dataset/call_kw/team/get_import_templates",
            "/web/dataset/call_kw/base_import.import/create",
        ]);

        await runAllTimers(); // wait for router pushState
        expect(location.href).toBe("https://www.hoot.test/odoo/import?active_model=team");
    });

    test.tags("desktop");
    test("batched import doesn't exit when a failure occurs", async () => {
        serverState.debug = "1";
        defineActions([
            {
                id: 2,
                name: "Partner List",
                res_model: "partner",
                type: "ir.actions.act_window",
                domain: "[]",
                views: [[false, "list"]],
            },
        ]);
        Partner._views = {
            list: `<list><field name="name"/></list>`,
        };
        patchWithCleanup(ImportAction.prototype, {
            get isBatched() {
                // make sure the UI displays the batched import options
                return true;
            },
        });
        mockService("notification", {
            add: (message) => {
                expect.step(message);
                return () => {};
            },
        });

        const steps = [
            (args) => executeImport(args, true),
            (args) => executeFailingImport(args[1][0]),
        ];

        onRpc("base_import.import", "execute_import", ({ args }) => steps.shift()(args));

        onRpc("/web/action/load", async (request) => {
            const { params } = await request.json();
            expect.step(`/web/action/load id=${params.action_id}`);
        });

        await mountWebClient();
        await getService("action").doAction(2);
        await getService("action").doAction(1);

        expect.verifySteps(["/web/action/load id=2", "/web/action/load id=1"]);

        const file = new File(["fake_file"], "fake_file.xlsx", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await contains("input#o_import_batch_limit").edit(1);

        await contains(".o_control_panel_main_buttons button:contains('Import')").click();
        await animationFrame();
        expect(".o_import_report.alert-danger").toHaveText("Incorrect value");
        expect.verifySteps(["Import failed: see errors below"]);
    });

    test("show translation column if more than one lang active", async () => {
        // Enable French language
        ResLang._records[1].active = true;
        patchWithCleanup(user, {
            lang: "en-US",
        });
        onRpc("base_import.import", "parse_preview", ({ args }) =>
            parsePreview(args[1], {
                headers: ["id", "name", "name@fr_FR"],
                data: ["test_lang", "Normal name", "Nom en français"],
            })
        );
        onRpc("base_import.import", "execute_import", ({ args }) => {
            expect.step("execute_import");
            expect(args[1]).toEqual([false, "name", "name@fr_FR"]);
            expect(args[2]).toEqual(["id", "name", "name@fr_fr"]);
        });
        redirect("/odoo/action-2");
        await mountWebClient();
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.xls", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();

        expect(".o_import_data_content table th").toHaveCount(4, {
            message: "A new column should be present for the selection of the language",
        });

        expect(
            ".o_import_data_content table tr:is(:nth-child(2), :nth-child(3)) td:nth-child(2)"
        ).toHaveText("Name");
        expect(".o_import_data_content table tr:nth-child(2) td:nth-child(3)").toHaveText(
            "English (US)"
        );
        expect(
            ".o_import_data_content table tr:nth-child(2) td:nth-child(3) .o_select_menu_toggler_slot span"
        ).toHaveClass("text-muted");
        expect(".o_import_data_content table tr:nth-child(3) td:nth-child(3)").toHaveText(
            "French / Français"
        );
        await contains(
            ".o_import_data_content table tr:nth-child(3) td:nth-child(3) [data-icon='close']"
        ).click();
        expect(".o_import_data_content table tr:nth-child(3) td:nth-child(3)").toHaveText(
            "English (US)"
        );
        await contains(
            ".o_import_data_content table tr:nth-child(3) td:nth-child(3) button"
        ).click();
        await contains(`.o-dropdown-item :contains("French / Français")`).click();

        await contains(".o_control_panel_main_buttons button:first-child").click();
        expect.verifySteps(["execute_import"]);
    });

    test.tags("desktop");
    test("local files are uploaded when picked", async () => {
        mockService("http", {
            post(route, params, readMethod) {
                if (route === "/base_import/upload_files") {
                    const names = params.ufile.map((file) => file.name);
                    expect.step(`upload reset=${params.reset} ${names}`);
                    return new Response(
                        JSON.stringify(params.ufile.map(({ name, size }) => ({ name, size })))
                    );
                }
                return super.post(route, params, readMethod);
            },
        });
        onRpc("base_import.import", "parse_preview", ({ args }) =>
            parsePreview(args[1], {
                fields: [
                    ...getFieldsTree(),
                    { id: "image", name: "image", string: "Image", fields: [], type: "binary" },
                ],
                headers: ["Display name", "Image"],
                matches: { 0: ["display_name"], 1: ["image"] },
                preview: [["Parent A"], ["a.png"]],
            })
        );
        onRpc("base_import.import", "execute_import", ({ args }) => {
            expect.step(`execute_import files_batch_max_size=${args[3].files_batch_max_size}`);
            return { ids: [1], messages: [], nextrow: 0, name: [] };
        });

        redirect("/odoo/action-2");
        await mountWebClient();
        await getService("action").doAction(1);
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([new File(["fake_file"], "fake_file.csv", { type: "text/plain" })]);
        await animationFrame();

        await contains(".o_import_data_sidepanel .o_import_file label .btn").click();
        await setInputFiles([
            new File(["aaa"], "a.png", { type: "image/png" }),
            new File(["bbb"], "b.png", { type: "image/png" }),
        ]);
        await expect.waitForSteps(["upload reset=1 a.png,b.png"]);
        await animationFrame();
        expect(".o_import_data_sidepanel .o_import_file .o_grid_span_2:first").toHaveText(
            "2 file(s) selected"
        );

        await contains(".o_control_panel_main_buttons button:contains('Import')").click();
        await expect.waitForSteps([`execute_import files_batch_max_size=${10 * 1024 * 1024}`]);
    });

    test.tags("desktop");
    test("import goes on while the server reports rows left", async () => {
        // batches are also limited by the size of uploaded files: there may be
        // more of them than estimated from the number of rows
        const nextrows = [1, 2, 0];
        onRpc("base_import.import", "execute_import", ({ args }) => {
            expect.step(`execute_import skip=${args[3].skip}`);
            return { ids: [args[3].skip + 1], messages: [], nextrow: nextrows.shift(), name: [] };
        });

        redirect("/odoo/action-2");
        await mountWebClient();
        await getService("action").doAction(1);
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([new File(["fake_file"], "fake_file.csv", { type: "text/plain" })]);
        await animationFrame();

        await contains(".o_control_panel_main_buttons button:contains('Import')").click();
        await expect.waitForSteps([
            "execute_import skip=0",
            "execute_import skip=1",
            "execute_import skip=2",
        ]);
    });

    test.tags("desktop");
    test("import stops when it does not move forward", async () => {
        onRpc("base_import.import", "execute_import", ({ args }) => {
            expect.step(`execute_import skip=${args[3].skip}`);
            return { ids: [1], messages: [], nextrow: 1, name: [] };
        });

        redirect("/odoo/action-2");
        await mountWebClient();
        await getService("action").doAction(1);
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([new File(["fake_file"], "fake_file.csv", { type: "text/plain" })]);
        await animationFrame();

        await contains(".o_control_panel_main_buttons button:contains('Import')").click();
        await expect.waitForSteps(["execute_import skip=0", "execute_import skip=1"]);
        await animationFrame();
        expect(".o_import_data_content .alert-danger").toHaveText(
            "The import stopped at line 2: it does not move forward."
        );
    });

    test.tags("desktop");
    test("the files listed are the ones the server has", async () => {
        let uploadFails = false;
        mockService("http", {
            post(route, params, readMethod) {
                if (route === "/base_import/upload_files") {
                    expect.step(`upload ${params.ufile.map((file) => file.name)}`);
                    if (uploadFails) {
                        return new Response("<!DOCTYPE html>", {
                            status: 500,
                            statusText: "Internal Server Error",
                        });
                    }
                    return new Response(
                        JSON.stringify(params.ufile.map(({ name, size }) => ({ name, size })))
                    );
                }
                return super.post(route, params, readMethod);
            },
        });
        onRpc("base_import.import", "parse_preview", ({ args }) =>
            parsePreview(args[1], {
                fields: [
                    ...getFieldsTree(),
                    { id: "image", name: "image", string: "Image", fields: [], type: "binary" },
                ],
                headers: ["Display name", "Image"],
                matches: { 0: ["display_name"], 1: ["image"] },
                preview: [["Parent A"], ["a.png"]],
            })
        );
        onRpc("base_import.import", "execute_import", () => {
            expect.step("execute_import");
            // the last batch is imported, with a warning: the user stays here
            return {
                ids: [1],
                messages: [{ type: "warning", message: "Be careful" }],
                nextrow: 0,
                name: [],
            };
        });
        const filesLabel = ".o_import_data_sidepanel .o_import_file .o_grid_span_2:first";

        redirect("/odoo/action-2");
        await mountWebClient();
        await getService("action").doAction(1);
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([new File(["fake_file"], "fake_file.csv", { type: "text/plain" })]);
        await animationFrame();

        await contains(".o_import_data_sidepanel .o_import_file label .btn").click();
        await setInputFiles([new File(["aaa"], "a.png", { type: "image/png" })]);
        await expect.waitForSteps(["upload a.png"]);
        await animationFrame();
        expect(filesLabel).toHaveText("1 file(s) selected");

        // a failed upload is rolled back: the server keeps a.png
        uploadFails = true;
        await contains(".o_import_data_sidepanel .o_import_file label .btn").click();
        await setInputFiles([new File(["bbb"], "b.png", { type: "image/png" })]);
        await expect.waitForSteps(["upload b.png"]);
        await animationFrame();
        expect(".o_notification").toHaveText(
            "The files could not be uploaded. 500 Internal Server Error"
        );
        expect(filesLabel).toHaveText("1 file(s) selected");

        // the server removes the uploaded files with the last batch
        await contains(".o_control_panel_main_buttons button:contains('Import')").click();
        await expect.waitForSteps(["execute_import"]);
        await animationFrame();
        expect(filesLabel).toHaveText("No file selected");
    });
});

test("field selection has a clear button", async () => {
    await mountWebClient();
    await getService("action").doAction(1);

    // Set and trigger the change of a file for the input
    const file = new File(["fake_file"], "fake_file.xlsx", { type: "text/plain" });
    await contains(".o_control_panel_main_buttons .o_import_file").click();
    await setInputFiles([file]);
    await animationFrame();
    await contains(".o_import_data_content .o_select_menu").selectDropdownItem("Bar");
    expect(".o_select_menu_toggler_clear").toHaveCount(2, {
        message: "clear button is present for each field to unselect it",
    });

    await contains(".o_select_menu_toggler_clear").click();
    expect("tr:nth-child(2) .o_select_menu").toHaveText("To import, select a field...");
});

test("locale separators only apply to CSV, not to other formats", async () => {
    let importCount = 0;
    onRpc("base_import.import", "execute_import", ({ args }) => {
        importCount++;
        expect.step(`import_${importCount}`);
        if (importCount === 1) {
            expect(args[3].float_thousand_separator).toBe(".", {
                message: "CSV uses locale thousands separator",
            });
            expect(args[3].float_decimal_separator).toBe(",", {
                message: "CSV uses locale decimal separator",
            });
        } else if (importCount === 2) {
            expect(args[3].float_thousand_separator).toBe(",", {
                message: "XLSX ignores locale and uses English thousands separator",
            });
            expect(args[3].float_decimal_separator).toBe(".", {
                message: "XLSX ignores locale and uses English decimal separator",
            });
        } else {
            expect(args[3].float_thousand_separator).toBe(".", {
                message: "re-uploaded CSV restores locale thousands separator",
            });
            expect(args[3].float_decimal_separator).toBe(",", {
                message: "re-uploaded CSV restores locale decimal separator",
            });
        }
    });

    await mountWebClient();
    patchWithCleanup(localization, { thousandsSep: ".", decimalPoint: "," });
    await getService("action").doAction(1);

    const csvFile = new File(["fake_file"], "data.csv", { type: "text/plain" });
    await contains(".o_control_panel_main_buttons .o_import_file").click();
    await setInputFiles([csvFile]);
    await animationFrame();
    await contains(".o_control_panel_main_buttons button:first-child").click();
    expect.verifySteps(["import_1"]);

    const xlsxFile = new File(["fake_file"], "data.xlsx", { type: "text/plain" });
    if (isSmall()) {
        await contains(".o_control_panel_main_buttons button.o-control-panel-adaptive-dropdown").click();
        await contains(".o-dropdown--menu .o_file_input_trigger").click();
    } else {
        await contains(".o_control_panel_main_buttons .o_file_input button").click();
    }
    await setInputFiles([xlsxFile]);
    await animationFrame();
    await contains(".o_control_panel_main_buttons button:first-child").click();
    expect.verifySteps(["import_2"]);

    const csvFile2 = new File(["fake_file"], "data.csv", { type: "text/plain" });
    if (isSmall()) {
        await contains(".o-dropdown--menu .o_file_input_trigger").click();
    } else {
        await contains(".o_control_panel_main_buttons .o_file_input button").click();
    }
    await setInputFiles([csvFile2]);
    await animationFrame();
    await contains(".o_control_panel_main_buttons button:first-child").click();
    expect.verifySteps(["import_3"]);
});

describe("Import a CSV", () => {
    test("formatting options for date and datetime options", async () => {
        mockService("http", {
            post(route, params) {
                expect.step(route);
                expect(params.ufile[0].name).toBe("fake_file.csv");
                return super.post(route, params);
            },
        });
        await mountWebClient();
        await getService("action").doAction(1);

        // Set and trigger the change of a file for the input
        const file = new File(["fake_file"], "fake_file.csv", { type: "text/plain" });
        await contains(".o_control_panel_main_buttons .o_import_file").click();
        await setInputFiles([file]);
        await animationFrame();
        expect(".o_import_date_format").toHaveAttribute("list", "list-5", {
            message: "a datalist is associated to the date input",
        });
        expect("label:contains(Date Format) sup").toHaveCount(1, {
            message: "a tooltip is displayed on the label of the option",
        });
        expect("datalist#list-5 option:first").toHaveValue("DD/MM/YYYY");
        expect(".o_import_datetime_format").toHaveAttribute("list", "list-6", {
            message: "a datalist is associated to the datetime input",
        });
        expect("label:contains(Datetime Format) sup").toHaveCount(1, {
            message: "a tooltip is displayed on the label of the option",
        });
        expect("datalist#list-6 option:first").toHaveValue("YYYY-MM-DD HH:mm:SS");
        expect(".o_import_action .o_import_data_content").toHaveCount(1);
        expect.verifySteps(["/base_import/set_file"]);
    });
});
