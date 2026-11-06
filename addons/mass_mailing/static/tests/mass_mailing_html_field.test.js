import { defineMailModels } from "@mail/../tests/mail_test_helpers";
import { beforeEach, describe, expect, test, waitUntil } from "@odoo/hoot";
import { click, waitFor } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { unmockedOrm } from "@web/../tests/_framework/module_set.hoot";
import {
    clickSave,
    contains,
    defineModels,
    fields,
    getPagerLimit,
    getPagerValue,
    models,
    mountView,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { user } from "@web/core/user";
import { FormController } from "@web/views/form/form_controller";
import { MassMailingHtmlField } from "../src/fields/html_field/mass_mailing_html_field";
import { MassMailingIframe } from "../src/iframe/mass_mailing_iframe";
import { ThemeSelector } from "../src/themes/theme_selector/theme_selector";
import { ThemeSelectorIframe } from "../src/themes/theme_selector/theme_selector_iframe";

class Mailing extends models.Model {
    _name = "mailing.mailing";

    display_name = fields.Char();
    subject = fields.Char();
    body_arch = fields.Html();
    body_html = fields.Html();
    mailing_model_id = fields.Many2one({ relation: "ir.model", string: "Recipients" });
    mailing_model_real = fields.Char({
        string: "Recipients Model Name (real)",
        compute: "compute_model_real",
    });
    mailing_model_name = fields.Char({ string: "Recipients Model Name" });
    state = fields.Selection({
        string: "Status",
        default: "draft",
        selection: [
            ["draft", "Draft"],
            ["in_queue", "In Queue"],
            ["sending", "Sending"],
            ["done", "Sent"],
        ],
    });

    compute_model_real() {
        for (const record of this) {
            record.mailing_model_real = this.env["ir.model"].browse([
                record.mailing_model_id,
            ])[0].model;
        }
    }

    action_fetch_favorites() {
        return [];
    }

    _records = [
        {
            id: 1,
            display_name: "Belgian Event promotion",
            mailing_model_id: 1,
        },
        {
            id: 2,
            display_name: "Sent Belgian Event promotion",
            mailing_model_id: 1,
            body_arch: `
                <div data_name="Mailing" class="o_layout oe_unremovable oe_unmovable o_empty_theme">
                    <div class="container o_mail_wrapper o_mail_regular oe_unremovable">
                        <div class="row">
                            <div class="col o_mail_no_options o_mail_wrapper_td bg-white oe_structure o_savable oe_empty" data-editor-message-default="true" data-editor-message="DRAG BUILDING BLOCKS HERE" contenteditable="true">
                                This element <t t-out="'should be inline'"/> as well as this one <t t-if="active"><t t-out="'inline2'"/></t>
                            </div>
                        </div>
                    </div>
                </div>
            `,
            state: "done",
        },
        {
            id: 3,
            display_name: "Readonly",
            mailing_model_id: 1,
            body_arch: `
                <div data_name="Mailing" class="o_layout oe_unremovable oe_unmovable o_default_theme">
                    <div class="container o_mail_wrapper o_mail_regular oe_unremovable">
                        <div class="row mw-100 mx-0">
                            <div class="col o_mail_no_options o_mail_wrapper_td bg-white oe_structure">
                                <section class="s_text_block o_mail_snippet_general" data-snippet="s_text_block">
                                    <div class="container">
                                        <p>Readonly</p>
                                    </div>
                                </section>
                            </div>
                        </div>
                    </div>
                </div>
            `,
            state: "done",
        },
        {
            id: 4,
            display_name: "Basic",
            mailing_model_id: 1,
            body_arch: `
                <div data_name="Mailing" class="o_layout oe_unremovable oe_unmovable o_basic_theme">
                    <div class="oe_structure">
                        <div class="o_mail_no_options">
                            <p>Basic</p>
                        </div>
                    </div>
                </div>
            `,
        },
        {
            id: 5,
            display_name: "Builder",
            mailing_model_id: 1,
            body_arch: `
                <div data_name="Mailing" class="o_layout oe_unremovable oe_unmovable o_empty_theme">
                    <div class="container o_mail_wrapper o_mail_regular oe_unremovable">
                        <div class="row mw-100 mx-0">
                            <div class="col o_mail_no_options o_mail_wrapper_td bg-white oe_structure">
                                <section class="s_text_block o_mail_snippet_general" data-snippet="s_text_block">
                                    <div class="container">
                                        <p>Builder</p>
                                    </div>
                                </section>
                            </div>
                        </div>
                    </div>
                </div>
            `,
        },
    ];
}

const publicAssetsCache = new Map();
class IrUiView extends models.Model {
    async render_public_asset(template, values) {
        const args = ["ir.ui.view", "render_public_asset", [template, values], {}];
        if (
            ["mass_mailing.email_designer_snippets", "mass_mailing.email_designer_themes"].includes(
                template
            )
        ) {
            if (!publicAssetsCache.has(template)) {
                publicAssetsCache.set(template, unmockedOrm(...args));
            }
            return publicAssetsCache.get(template);
        }
        return unmockedOrm(...args);
    }
}

class IrModel extends models.Model {
    _name = "ir.model";

    name = fields.Char();
    display_name = fields.Char();
    model = fields.Char();

    _records = [
        {
            id: 1,
            name: "Event",
            display_name: "Event",
            model: "event",
        },
    ];
}

class Event extends models.Model {
    _name = "event";

    name = fields.Char();
    country = fields.Char();

    _records = [{ id: 1, name: "BE Event", country: "be" }];
}

defineMailModels();
defineModels([IrModel, IrUiView, Mailing, Event]);

const mailViewArch = `
<form>
    <field name="mailing_model_name" invisible="1"/>
    <field name="mailing_model_id" invisible="1"/>
    <field name="mailing_model_real" invisible="1"/>
    <field name="state" invisible="1"/>
    <field name="body_html" class="o_mail_body_inline" readonly="true"/>
    <field name="body_arch" class="o_mail_body_mailing" widget="mass_mailing_html"
        options="{
            'inline_field': 'body_html',
            'dynamic_placeholder': true,
            'dynamic_placeholder_model_reference_field': 'mailing_model_real'
            }" readonly="state in ('sending', 'done')"/>
</form>
`;

/**
 * @type {MassMailingHtmlField}
 */
let htmlField, themeSelector;
describe.current.tags("desktop");
beforeEach(() => {
    htmlField = undefined;
    themeSelector = undefined;
    patchWithCleanup(MassMailingHtmlField.prototype, {
        setup() {
            super.setup();
            htmlField = this;
        },
    });
    patchWithCleanup(ThemeSelector.prototype, {
        setup() {
            super.setup();
            themeSelector = this;
        },
    });
});

/**
 * The ThemeSelector rendering is optimized to minimize UX transition delays
 * for the user, but that makes it a bit tricky to wait for in tests. This
 * function properly waits for everything required to select a theme/favorite
 * by clicking on it.
 */
async function waitForThemeSelector() {
    await waitFor(".o_mass_mailing_theme_selector_iframe_container iframe:not([hidden])", {
        timeout: 3000,
    });
    await waitUntil(
        () =>
            themeSelector &&
            themeSelector.props.favoriteThemes.promise &&
            !themeSelector.state.loading,
        { timeout: 3000 }
    );
    await waitFor(":iframe .o_mailing_template_preview_wrapper [data-name]", {
        timeout: 3000,
    });
}

describe("field HTML", () => {
    beforeEach(() => {
        // Css assets are not needed for these tests.
        patchWithCleanup(MassMailingIframe.prototype, {
            loadIframeAssets() {
                return {
                    "mass_mailing.assets_iframe_style": {
                        toggle: () => {},
                    },
                    "mass_mailing.assets_inside_basic_editor_iframe": {
                        toggle: () => {},
                    },
                    "mass_mailing.assets_inside_builder_iframe": {
                        toggle: () => {},
                    },
                };
            },
        });
        patchWithCleanup(ThemeSelectorIframe.prototype, {
            loadIframeAssets() {},
            getStyleSheets() {
                return Promise.resolve([]);
            },
        });
    });
    test("save arch and html", async () => {
        onRpc("web_save", ({ args }) => {
            expect(args[1].body_arch).toMatch(/^<div/);
            expect(args[1].body_html).toMatch(/^<table/);
            expect.step("web_save mail body");
        });
        await mountView({
            type: "form",
            resModel: "mailing.mailing",
            resId: 1,
            arch: mailViewArch,
        });
        expect(".o_mass_mailing_iframe_wrapper iframe").toHaveClass("d-none");
        await waitForThemeSelector();
        await contains(":iframe .o_mailing_template_preview_wrapper [data-name='empty']").click();
        await waitFor(".o_mass_mailing_iframe_wrapper iframe:not(.d-none)");
        expect(await waitFor(":iframe .o_layout", { timeout: 3000 })).toHaveClass("o_empty_theme");
        await clickSave();
        await expect.waitForSteps(["web_save mail body"]);
    });
    test("t-out field in uneditable mode inline", async () => {
        await mountView({
            type: "form",
            resModel: "mailing.mailing",
            resId: 2,
            arch: mailViewArch,
        });
        await waitFor(".o_mass_mailing_iframe_wrapper iframe:not(.d-none)");
        const t1 = await waitFor(":iframe [t-out*=should]", { timeout: 3000 });
        const t2 = await waitFor(":iframe [t-if]");
        const t3 = await waitFor(":iframe [t-out*=inline2]");

        // assert that we are in readonly mode (sanity check)
        expect(":iframe .o_mass_mailing_value.o_readonly").toHaveCount(1);

        expect(":iframe t").toHaveCount(3);

        // assert that t elements style has inline attribute
        expect(t1).toHaveAttribute("data-oe-t-inline", "true");
        expect(t2).toHaveAttribute("data-oe-t-inline", "true");
        expect(t3).toHaveAttribute("data-oe-t-inline", "true");
    });
    test("switch out from a notebook tab with html field should update the record", async () => {
        const arch = `
            <form>
                <field name="mailing_model_name" invisible="1"/>
                <field name="mailing_model_id" invisible="1"/>
                <field name="mailing_model_real" invisible="1"/>
                <field name="state" invisible="1"/>
                <notebook>
                    <page string="body_arch" name="body_arch">
                        <field name="body_arch" class="o_mail_body_mailing" widget="mass_mailing_html"
                            options="{
                                'inline_field': 'body_html',
                                'dynamic_placeholder': true,
                                'dynamic_placeholder_model_reference_field': 'mailing_model_real'
                                }" readonly="state in ('sending', 'done')"/>
                    </page>
                    <page string="body_html" name="body_html">
                        <field name="body_html" class="o_mail_body_inline" readonly="true"/>
                    </page>
                </notebook>
            </form>
        `;
        await mountView({
            type: "form",
            resModel: "mailing.mailing",
            resId: 5,
            arch,
        });
        await waitFor(":iframe .o_layout .container:contains(Builder)", { timeout: 3000 });
        // ensure conversion of the existing html content
        await htmlField.commitChanges();
        const oldConvert = htmlField.converter.convertToEmailHtml;
        const { promise: conversionDelay, resolve: resumeConversion } = Promise.withResolvers();
        htmlField.converter.convertToEmailHtml = (fragment, config) =>
            conversionDelay.then(() => oldConvert(fragment, config));
        const p = htmlField.editor.editable.querySelector("p");
        p.append(htmlField.editor.document.createTextNode("Updated"));
        htmlField.editor.shared.history.addStep();
        await contains(".o_notebook .nav-link[name='body_html']").click();
        await animationFrame();
        await waitFor(".o_notebook .nav-link[name='body_html']");
        resumeConversion();
        expect(
            (
                await waitFor(".o_field_widget[name='body_html']:contains(BuilderUpdated)", {
                    timeout: 3000,
                })
            ).innerText.trim()
        ).toBe("BuilderUpdated");
    });
    test("beforeLeave a FormController with html field should save the record", async () => {
        let formController;
        patchWithCleanup(FormController.prototype, {
            setup() {
                formController = this;
                super.setup();
            },
        });
        const arch = `
            <form>
                <field name="mailing_model_name" invisible="1"/>
                <field name="mailing_model_id" invisible="1"/>
                <field name="mailing_model_real" invisible="1"/>
                <field name="state" invisible="1"/>
                <notebook>
                    <page string="body_arch" name="body_arch">
                        <field name="body_arch" class="o_mail_body_mailing" widget="mass_mailing_html"
                            options="{
                                'inline_field': 'body_html',
                                'dynamic_placeholder': true,
                                'dynamic_placeholder_model_reference_field': 'mailing_model_real'
                                }" readonly="state in ('sending', 'done')"/>
                        <field name="body_html" class="o_mail_body_inline" readonly="true"/>
                    </page>
                </notebook>
            </form>
        `;
        await mountView({
            type: "form",
            resModel: "mailing.mailing",
            resId: 5,
            arch,
        });
        await waitFor(":iframe .o_layout .container:contains(Builder)", { timeout: 3000 });
        // ensure conversion of the existing html content
        await htmlField.commitChanges();
        expect(
            (
                await waitFor(".o_field_widget[name='body_html']:contains(Builder)", {
                    timeout: 3000,
                })
            ).innerText.trim()
        ).toBe("Builder");
        const p = htmlField.editor.editable.querySelector("p");
        p.append(htmlField.editor.document.createTextNode("Updated"));
        htmlField.editor.shared.history.addStep();
        await formController.beforeLeave();
        expect(
            (
                await waitFor(".o_field_widget[name='body_html']:contains(BuilderUpdated)", {
                    timeout: 3000,
                })
            ).innerText.trim()
        ).toBe("BuilderUpdated");
    });
    test("builder in modal -- owl reconciliation iframe unload", async () => {
        // Related to ad-hoc fix where in modal, some editor's popovers
        // get to be spawned before the modal in the DOM and in OWL
        // When those popovers are killed, OWL tries to reconcile its element List
        // in OverlayContainer, displaces the node that contains the iframe
        // and the editor subsequently crashes
        patchWithCleanup(user, {
            checkAccessRight() {
                return true;
            },
        });
        const base64Img =
            "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII=";
        onRpc("/html_editor/get_image_info", () => ({
            original: { image_src: base64Img },
        }));
        class SomeModel extends models.Model {
            _name = "some.model";
            mailing_ids = fields.One2many({ relation: "mailing.mailing" });

            _records = [
                {
                    id: 1,
                    mailing_ids: [1],
                },
            ];
        }

        Mailing._views["form"] = mailViewArch;
        defineModels([SomeModel]);
        const arch = `<form><field name="mailing_ids"> <list><field name="display_name" /></list> </field></form>`;
        await mountView({
            type: "form",
            resModel: "some.model",
            arch,
            resId: 1,
        });
        await contains(".o_data_cell").click();
        await waitFor(".o_dialog", { timeout: 3000 });
        await waitForThemeSelector();
        await contains(
            ".o_dialog :iframe .o_mailing_template_preview_wrapper [data-name='event']",
            { timeout: 3000 }
        ).click();
        await waitFor(".o_dialog .o_mass_mailing-builder_sidebar .o_snippet_thumbnail", {
            timeout: 3000,
        });
        await contains(".o_dialog :iframe .s_text_block", { timeout: 3000 }).click();
        await waitFor(
            ".o_dialog .o_mass_mailing-builder_sidebar .options-container-header:contains(Text)",
            { timeout: 3000 }
        );
        const overlayOptionsSelect =
            ".o-main-components-container .o-overlay-container .o_overlay_options";
        await waitFor(overlayOptionsSelect + ":has(button[title='Move up'])");
        await contains(".o_dialog :iframe img").click();
        await waitFor(overlayOptionsSelect + ":not(:has(button[title='Move up']))");
    });
    test("preprocess some domain", async () => {
        await mountView({
            type: "form",
            resModel: "mailing.mailing",
            resId: 1,
            arch: mailViewArch,
        });
        await waitForThemeSelector();
        await contains(":iframe .o_mailing_template_preview_wrapper [data-name='default']").click();
        await waitFor(".o_mass_mailing_iframe_wrapper iframe:not(.d-none)");
        expect(
            await waitFor(".o_mass_mailing_iframe_wrapper :iframe .o_layout", { timeout: 3000 })
        ).toHaveClass("o_default_theme");
        const section = await waitFor(".o_mass_mailing_iframe_wrapper :iframe section", {
            timeout: 3000,
        });
        await click(section);
        await waitFor(
            ".o-snippets-menu:has([data-action-id='dataAttributeChangeAction'].active:contains(Visible))",
            { timeout: 3000 }
        );
        section.dataset.filterDomain = JSON.stringify([["id", "=", 1]]);
        htmlField.editor.config.onChange({ isPreviewing: false });
        await waitFor(".o-snippets-menu [data-label='Domain']", { timeout: 3000 });
        expect(".o-snippets-menu [data-label='Domain'] span.fa-filter + span").toHaveText("Id = 1");
        await clickSave();
        const table = await waitFor(".o_mail_body_inline table[t-if]", { timeout: 3000 });
        expect(table).toHaveAttribute("t-if", 'object.filtered_domain([("id", "=", 1)])');
    });
    test(`Switching mailing records in the Form view properly switches between basic Editor, HtmlBuilder and readonly`, async () => {
        await mountView({
            resModel: "mailing.mailing",
            type: "form",
            arch: mailViewArch,
            resIds: [3, 4, 5],
            resId: 3,
        });
        // readonly default
        expect(await waitFor(":iframe .o_layout", { timeout: 3000 })).toHaveClass(
            "o_default_theme"
        );
        expect(getPagerValue()).toEqual([1]);
        expect(getPagerLimit()).toBe(3);
        expect(htmlField.state.activeTheme).toBe("default");
        expect(".o_mass_mailing-builder_sidebar").toHaveCount(0);
        // editable basic
        await contains(`.o_pager_next`).click();
        await waitFor(".o_mass_mailing_iframe_wrapper :iframe .o_layout.o_basic_theme:only-child", {
            timeout: 3000,
        });
        expect(getPagerValue()).toEqual([2]);
        expect(htmlField.state.activeTheme).toBe("basic");
        expect(".o_mass_mailing-builder_sidebar").toHaveCount(0);
        // editable builder
        await contains(`.o_pager_next`).click();
        await waitFor(".o_mass_mailing_iframe_wrapper :iframe .o_layout.o_empty_theme:only-child", {
            timeout: 3000,
        });
        expect(getPagerValue()).toEqual([3]);
        expect(htmlField.state.activeTheme).toBe("empty");
        expect(".o_mass_mailing-builder_sidebar").toHaveCount(1);
        // readonly default
        await contains(`.o_pager_next`).click();
        await waitFor(
            ".o_mass_mailing_iframe_wrapper :iframe .o_layout.o_default_theme:only-child",
            { timeout: 3000 }
        );
        expect(getPagerValue()).toEqual([1]);
        expect(htmlField.state.activeTheme).toBe("default");
        expect(".o_mass_mailing-builder_sidebar").toHaveCount(0);
    });
    test("save webp images as png", async () => {
        Mailing._records.push({
            id: 6,
            display_name: "WebP",
            mailing_model_id: 1,
            body_arch: `
                <div data_name="Mailing" class="o_layout oe_unremovable oe_unmovable o_empty_theme">
                    <div class="container o_mail_wrapper o_mail_regular oe_unremovable">
                        <div class="row mw-100 mx-0">
                            <div class="col o_mail_no_options o_mail_wrapper_td bg-white oe_structure">
                                <section class="s_text_block o_mail_snippet_general" data-snippet="s_text_block">
                                    <div class="container">
                                        <p><img src="/web/static/img/logo.png?.webp"></p>
                                        <div style="background-image: url('/web/static/img/logo2.png?.webp');"><p>bg</p></div>
                                    </div>
                                </section>
                            </div>
                        </div>
                    </div>
                </div>
            `,
        });
        onRpc("/html_editor/get_image_info", async (request) => {
            const { params } = await request.json();
            const id = params.src === "/web/static/img/logo.png" ? 101 : 102;
            return {
                original: {
                    id,
                    image_src: `/web/image/${id}-a/image.webp`,
                    mimetype: "image/webp",
                },
            };
        });
        for (const id of [101, 102]) {
            onRpc(`/html_editor/modify_image/${id}`, async (request) => {
                const { params } = await request.json();
                expect.step(`modify_image ${params.mimetype} ${params.name}`);
                return `/web/image/${id + 100}-a/image.png`;
            });
        }
        onRpc("web_save", ({ args }) => {
            for (const field of ["body_arch", "body_html"]) {
                expect(args[1][field]).toInclude('src="/web/image/201-a/image.png"');
                expect(args[1][field]).toInclude("/web/image/202-a/image.png");
                expect(args[1][field]).not.toInclude("?.webp");
            }
            expect.step("web_save");
        });
        await mountView({
            type: "form",
            resModel: "mailing.mailing",
            resId: 6,
            arch: mailViewArch,
        });
        await waitFor(":iframe .o_layout .container:contains(bg)", { timeout: 3000 });
        await clickSave();
        await expect.waitForSteps([
            "modify_image image/png image.png",
            "modify_image image/png image.png",
            "web_save",
        ]);
    });
});
