import { redo, undo } from "@html_editor/../tests/_helpers/user_actions";
import { before, describe, expect, test } from "@odoo/hoot";
import { animationFrame, edit, press } from "@odoo/hoot-dom";
import {
    contains,
    defineModels,
    fields,
    models,
    onRpc,
    patchWithCleanup,
    webModels,
} from "@web/../tests/web_test_helpers";
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
    setupWebsiteBuilderWithSnippet,
} from "@website/../tests/builder/website_helpers";

class HrJob extends models.Model {
    _name = "hr.job";
    name = fields.Char();
    _records = [{ id: 42, name: "Test job" }];
}
defineModels([HrJob]);

patch(webModels.IrModel.prototype, {
    get_compatible_form_models() {
        return [
            {
                id: 687,
                model: "hr.applicant",
                name: "Applicant",
                website_form_label: "Apply for a Job",
                website_form_key: "apply_job",
            },
            {
                id: 85,
                model: "res.partner",
                name: "Contact",
                website_form_label: "Create a Customer",
                website_form_key: "create_customer",
            },
            {
                id: 184,
                model: "mail.mail",
                name: "Outgoing Mails",
                website_form_label: "Send an E-mail",
                website_form_key: "send_mail",
            },
        ];
    },
});

defineWebsiteModels();

describe("Form action options", () => {
    before(() => {
        // reduced version of form_editor_actions
        registry
            .category("website.form_editor_actions")
            .add("apply_job", {
                formFields: [
                    { type: "char", name: "partner_name", fillWith: "name", string: "Your Name" },
                ],
                fields: [
                    { name: "job_id", type: "many2one", relation: "hr.job", string: "Applied Job" },
                ],
                successPage: "/job-thank-you",
            })
            .add("create_customer", {
                formFields: [
                    { type: "char", name: "name", fillWith: "name", string: "Your Name" },
                    { type: "many2many", name: "job_ids", relation: "hr.job", string: "Jobs" },
                ],
                fields: [
                    {
                        name: "job_id",
                        type: "many2one",
                        relation: "hr.job",
                        string: "Preferred Job",
                        required: true,
                    },
                    { name: "ref", type: "char", string: "Reference" },
                ],
            });
    });

    test("change action of form changes available options", async () => {
        await setupWebsiteBuilderWithSnippet("s_website_form");

        await contains(":iframe section").click();
        await contains("[data-label='Action'] button:contains('Send an E-mail')").click();
        await contains("div.o-dropdown-item:contains('Apply for a Job')").click();

        await animationFrame();
        expect("span:contains('Applied Job')").toHaveCount(1);
        expect("[data-label='URL'] input").toHaveValue("/job-thank-you");

        await contains("[data-label='Action'] button:contains('Apply for a Job')").click();
        await contains("div.o-dropdown-item:contains('Create a Customer')").click();

        expect("span:contains('Applied Job')").toHaveCount(0);
        expect("[data-label='URL'] input").toHaveValue("/contactus-thank-you");
    });

    test("selecting a form action field record doesn't prefetch all records", async () => {
        onRpc("hr.job", "search_read", () => {
            expect.step("search_read"); // shouldn't be called.
        });
        onRpc("hr.job", "name_search", ({ kwargs }) => {
            expect.step(`name_search: limit ${kwargs.limit}`);
        });
        onRpc("get_authorized_fields", () => ({}));

        await setupWebsiteBuilderWithSnippet("s_website_form");

        await contains(":iframe section").click();
        await contains("[data-label='Action'] button:contains('Send an E-mail')").click();
        await contains("div.o-dropdown-item:contains('Apply for a Job')").click();

        await contains("[data-label='Applied Job'] button:contains('Choose a record...')").click();
        expect.verifySteps([`name_search: limit 6`]);
        await contains("span.o-dropdown-item:contains('Test job')").click();
        expect(":iframe form .s_website_form_field.s_website_form_dnone").toHaveCount(1);
        expect(":iframe form .s_website_form_field.s_website_form_dnone input").toHaveAttribute(
            "name",
            "job_id"
        );
        expect(":iframe form .s_website_form_field.s_website_form_dnone input").toHaveValue("42");

        await contains("[data-label='Applied Job'] button[aria-label='Unselect']").click();
        expect(":iframe form .s_website_form_field.s_website_form_dnone").toHaveCount(0);
    });

    test("relational form fields of a form action are rendered with their records", async () => {
        onRpc("get_authorized_fields", () => ({}));
        await setupWebsiteBuilderWithSnippet("s_website_form");

        await contains(":iframe section").click();
        await contains("[data-label='Action'] button:contains('Send an E-mail')").click();
        await contains("div.o-dropdown-item:contains('Create a Customer')").click();

        expect(":iframe form [data-name='job_ids'] input[type='checkbox']").toHaveCount(1);
        expect(":iframe form [data-name='job_ids'] input[type='checkbox']").toHaveAttribute(
            "value",
            "42"
        );
    });

    test("required form action field can't be unselected", async () => {
        onRpc("get_authorized_fields", () => ({}));
        await setupWebsiteBuilderWithSnippet("s_website_form");

        await contains(":iframe section").click();
        await contains("[data-label='Action'] button:contains('Send an E-mail')").click();
        await contains("div.o-dropdown-item:contains('Create a Customer')").click();

        await contains("[data-label='Preferred Job'] button:contains('Choose a record...')").click();
        await contains("span.o-dropdown-item:contains('Test job')").click();
        expect(":iframe form .s_website_form_dnone input[name='job_id']").toHaveValue("42");
        expect("[data-label='Preferred Job'] button[aria-label='Unselect']").toHaveCount(0);
    });

    test("char form action field keeps its raw value", async () => {
        onRpc("get_authorized_fields", () => ({}));
        await setupWebsiteBuilderWithSnippet("s_website_form");

        await contains(":iframe section").click();
        await contains("[data-label='Action'] button:contains('Send an E-mail')").click();
        await contains("div.o-dropdown-item:contains('Create a Customer')").click();

        await contains("[data-label='Reference'] input").edit("REF-1");
        expect(":iframe form .s_website_form_dnone input[name='ref']").toHaveValue("REF-1");
        expect("[data-label='Reference'] input").toHaveValue("REF-1");
    });
});

test("'Author' field's type stays selected when you modify the option list", async () => {
    onRpc("get_authorized_fields", () => ({
        author_id: {
            name: "author_id",
            relation: "res.partner",
            string: "Author",
            type: "many2one",
        },
    }));
    await setupWebsiteBuilder(
        `<section class="s_website_form" data-snippet="s_website_form" data-name="Form">
            <div class="container-fluid">
            <form action="/website/form/" method="post" class="o_mark_required" data-model_name="mail.mail">
                <div class="s_website_form_rows">
                    <div data-name="Field" class="s_website_form_field s_website_form_required" data-type="many2one">
                        <div class="row">
                            <label class="s_website_form_label" for="oyeqnysxh10b">
                                <span class="s_website_form_label_content">Author</span>
                            </label>
                        <select class="form-select s_website_form_input" required="" id="oyeqnysxh10b" name="author_id" />
                        </div>
                    </div>
                </div>
            </form>
            </div>
        </section>`
    );

    await contains(":iframe section span:contains(Author)").click();
    await contains(".hb-row[data-label='Type'] button.o-dropdown-caret:contains('Author')").click();
    expect(".o_popover [data-action-value='author_id']").toHaveClass("active");
    await contains(".hb-row button.o-dropdown-caret:contains('Add')").click();
    await contains(".o_popover .o-hb-select-dropdown-item").click();
    // check that the author is still marked as selected
    await contains(".hb-row[data-label='Type'] button.o-dropdown-caret:contains('Author')").click();
    expect(".o_popover [data-action-value='author_id']").toHaveClass("active");
});

test("undo redo add form field", async () => {
    onRpc("get_authorized_fields", () => ({}));
    const { getEditor } = await setupWebsiteBuilder(
        `<section class="s_website_form"><form data-model_name="mail.mail">
            <div class="s_website_form_field"><label class="s_website_form_label" for="contact1">Name</label><input id="contact1" class="s_website_form_input"/></div>
            <div class="s_website_form_submit">
                <div class="s_website_form_label"/>
                <a>Submit</a>
            </div>
        </form></section>`
    );
    const editor = getEditor();

    await contains(":iframe section").click();
    await contains("button[title='Add a new field at the end']").click();

    expect(":iframe span.s_website_form_label_content").toHaveCount(1);
    undo(editor);
    redo(editor);
    expect(":iframe span.s_website_form_label_content").toHaveCount(1);

    await contains(":iframe span.s_website_form_label_content").click();
    await contains("button[title='Add a new field after this one']").click();

    expect(":iframe span.s_website_form_label_content").toHaveCount(2);
    undo(editor);
    undo(editor);
    expect(":iframe span.s_website_form_label_content").toHaveCount(0);
});

test("empty placeholder selection input for selection field", async () => {
    onRpc("get_authorized_fields", () => ({}));
    const { getEditor } = await setupWebsiteBuilder(
        `<section class="s_website_form"><form data-model_name="mail.mail">
            <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="many2one">
                <div class="row s_col_no_resize s_col_no_bgcolor">
                    <label class="col-form-label col-sm-auto s_website_form_label" for="ozp7022vqhe">
                        <span class="s_website_form_label_content">Selection Field</span>
                    </label>
                    <div class="col-sm">
                        <select class="form-select s_website_form_input" name="Phone Number" id="ozp7022vqhe">
                            <option id="ozp7022vqhe0" value="Option 1">Option 1</option>
                            <option id="ozp7022vqhe1" value="Option 2">Option 2</option>
                            <option id="ozp7022vqhe2" value="Option 3">Option 3</option>
                        </select>
                    </div>
                </div>
            </div>
            <div class="s_website_form_submit">
                <div class="s_website_form_label"/>
                <a>Submit</a>
            </div>
        </form></section>`
    );
    getEditor();
    expect(":iframe select option").toHaveCount(3);
    await contains(":iframe .s_website_form_field[data-type='many2one'").click();
    await contains(".o_we_table_wrapper input[type='checkbox']").click();
    expect(":iframe select option").toHaveCount(4);
    expect(":iframe select option:eq(0)").toHaveText("");
});

test("Set 'Message' as form success action and show/hide the message preview", async () => {
    await setupWebsiteBuilderWithSnippet("s_website_form");
    await contains(":iframe section.s_website_form").click();
    expect(".options-container[data-container-title='Form']").toHaveCount(1);

    await contains(".options-container [data-label='On Success'] button").click();
    await contains("div[data-action-id='onSuccess'][data-action-value='message']").click();
    expect(":iframe .s_website_form_end_message.d-none").toHaveCount(1);

    await contains(".options-container [data-action-id='toggleEndMessage']").click();
    expect(":iframe .o_show_form_success_message").toHaveCount(2);
    await contains(".options-container [data-action-id='toggleEndMessage']").click();
    expect(":iframe .o_show_form_success_message").toHaveCount(0);
});

test("Undo change of default value of a text field", async () => {
    onRpc("get_authorized_fields", () => ({}));
    const builder = await setupWebsiteBuilderWithSnippet("s_website_form");

    const questionInputSelector = ":iframe .s_website_form_field:contains(Your Question) textarea";
    expect(questionInputSelector).toHaveProperty("value", "");
    await contains(questionInputSelector).click();
    await contains('[data-label="Default Value"] input').fill("hello");
    expect(questionInputSelector).toHaveProperty("value", "hello");
    undo(builder.getEditor());
    expect(questionInputSelector).toHaveProperty("value", "");

    const subjectInputSelector = ":iframe .s_website_form_field:contains(Subject) input";
    expect(subjectInputSelector).toHaveProperty("value", "");
    await contains(subjectInputSelector).click();
    await contains('[data-label="Default Value"] input').fill("hello");
    expect(subjectInputSelector).toHaveProperty("value", "hello");
    undo(builder.getEditor());
    expect(subjectInputSelector).toHaveProperty("value", "");
});

const formWithCondition = `
<section class="s_website_form"><form data-model_name="mail.mail">
     <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="char">
         <div class="row s_col_no_resize s_col_no_bgcolor">
             <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="first">
                 <span class="s_website_form_label_content">a</span>
             </label>
             <div class="col-sm">
                 <input class="form-control s_website_form_input" type="text" name="a" id="first"/>
             </div>
         </div>
     </div>
     <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom s_website_form_field_hidden_if d-none" data-type="char" data-visibility-dependency="a" data-visibility-comparator="set">
         <div class="row s_col_no_resize s_col_no_bgcolor">
             <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="second">
                 <span class="s_website_form_label_content">b</span>
             </label>
             <div class="col-sm">
                 <input class="form-control s_website_form_input" type="text" name="b" id="second"/>
             </div>
         </div>
     </div>
     <div class="s_website_form_submit">
        <div class="s_website_form_label"/>
        <a>Submit</a>
    </div>
</form></section>
`;

test("Remove visibility dependency on field unavailable (change first)", async () => {
    onRpc("get_authorized_fields", () => ({}));
    const { getEditor } = await setupWebsiteBuilder(formWithCondition);
    getEditor();
    await contains(":iframe input[name=a]").click();
    await contains("[data-label=Label] input").click();
    await contains("[data-label=Label] input").edit("b");
    expect(":iframe .s_website_form_field:not([data-visibility-dependency])").toHaveCount(2);
});

test("Remove visibility dependency on field unavailable (change second)", async () => {
    onRpc("get_authorized_fields", () => ({}));
    const { getEditor } = await setupWebsiteBuilder(formWithCondition);
    getEditor();
    await contains(":iframe input[name=b]").click();
    await contains("[data-label=Label] input").click();
    await contains("[data-label=Label] input").edit("a");
    expect(":iframe .s_website_form_field:not([data-visibility-dependency])").toHaveCount(2);
});

const formWithConditionOnChexbox = `
<section class="s_website_form"><form data-model_name="mail.mail">
    <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="one2many">
        <div class="row s_col_no_resize s_col_no_bgcolor">
            <label class="col-sm-auto s_website_form_label" style="width: 200px" for="ofwe8fyqws37">
                <span class="s_website_form_label_content">Custom Text</span>
            </label>
            <div class="col-sm">
                <div class="row s_col_no_resize s_col_no_bgcolor s_website_form_multiple" data-name="Custom Text" data-display="horizontal">
                    <div class="checkbox col-12 col-lg-4 col-md-6">
                        <div class="form-check">
                            <input type="checkbox" class="s_website_form_input form-check-input" id="ofwe8fyqws370" name="Custom Text" value="Option 1" data-fill-with="undefined">
                            <label class="form-check-label s_website_form_check_label" for="ofwe8fyqws370">Option 1</label>
                        </div>
                    </div>
                    <div class="checkbox col-12 col-lg-4 col-md-6">
                        <div class="form-check">
                            <input type="checkbox" class="s_website_form_input form-check-input" id="ofwe8fyqws371" name="Custom Text" value="Option 2">
                            <label class="form-check-label s_website_form_check_label" for="ofwe8fyqws371">Option 2</label>
                        </div>
                    </div>
                    <div class="checkbox col-12 col-lg-4 col-md-6">
                        <div class="form-check">
                            <input type="checkbox" class="s_website_form_input form-check-input" id="ofwe8fyqws372" name="Custom Text" value="Option 3">
                            <label class="form-check-label s_website_form_check_label" for="ofwe8fyqws372">Option 3</label>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
     <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom s_website_form_field_hidden_if d-none" data-type="char" data-visibility-dependency="Custom Text" data-visibility-condition="Option 1" data-visibility-comparator="selected">
         <div class="row s_col_no_resize s_col_no_bgcolor">
             <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="second">
                 <span class="s_website_form_label_content">b</span>
             </label>
             <div class="col-sm">
                 <input class="form-control s_website_form_input" type="text" name="b" id="second"/>
             </div>
         </div>
     </div>
     <div class="s_website_form_submit">
        <div class="s_website_form_label"/>
        <a>Submit</a>
    </div>
</form></section>
`;

const changeFieldAndCheckDependency = async (
    changeFieldAction,
    fieldDependencyName = "Option 1"
) => {
    onRpc("get_authorized_fields", () => ({}));
    await setupWebsiteBuilder(formWithConditionOnChexbox);
    await contains(":iframe input[value='Option 2']").click();
    await changeFieldAction();
    await contains(":iframe input[name='b']").click();
    await contains(`#hidden_condition_no_text_opt:contains(${fieldDependencyName})`).click();
};

test("Correctly set field dependency name at field rename", async () => {
    await changeFieldAndCheckDependency(
        async () => await contains("input[data-id='1']").edit("newName")
    );
    expect(".o-main-components-container  .o-dropdown-item:contains('Option 3')").toHaveCount(1);
    expect(".o-main-components-container  .o-dropdown-item:contains('newName')").toHaveCount(1);
});

test("Correctly set field dependency name at field addition", async () => {
    await changeFieldAndCheckDependency(
        async () => await contains("button.builder_list_add_item").click()
    );
    expect(".o-main-components-container  .o-dropdown-item:contains('Option 2')").toHaveCount(1);
    expect(".o-main-components-container  .o-dropdown-item:contains('Option 3')").toHaveCount(1);
    expect(".o-main-components-container  .o-dropdown-item:contains('Item')").toHaveCount(1);
});

test("Correctly set field dependency name at selected field rename", async () => {
    const newName = "newName";
    await changeFieldAndCheckDependency(
        async () => await contains("input[data-id='0']").edit(newName),
        newName
    );
    expect(".o-main-components-container  .o-dropdown-item:contains('Option 3')").toHaveCount(1);
    expect(".o-main-components-container  .o-dropdown-item:contains('Option 2')").toHaveCount(1);
    expect(`.o-main-components-container  .o-dropdown-item:contains('${newName}')`).toHaveCount(1);
});

test("Changing max files number option updates file input 'multiple' attribute", async () => {
    onRpc("get_authorized_fields", () => ({}));
    await setupWebsiteBuilder(`
    <section class="s_website_form" data-vcss="001" data-snippet="s_website_form" data-name="Form">
        <form data-model_name="mail.mail">
            <div class="s_website_form_rows">
                <div data-name="Field" class="s_website_form_field s_website_form_custom" data-type="binary">
                    <label class="s_website_form_label" for="o3xe8o85w0ct">
                        <span class="s_website_form_label_content">File Upload</span>
                    </label>
                    <input type="file" class="form-control s_website_form_input"
                        name="File Upload" required id="o3xe8o85w0ct"
                        data-max-files-number="1" data-max-file-size="64">
                </div>
            </div>
        </form>
    </section>
        `);
    expect(":iframe input[type=file]").toHaveAttribute("data-max-files-number", "1");
    expect(":iframe input[type=file]").not.toHaveAttribute("multiple");
    await contains(":iframe .s_website_form_input").click();
    await contains(".options-container div[data-action-id='setMultipleFiles'] input").edit("2");
    expect(":iframe input[type=file]").toHaveAttribute("data-max-files-number", "2");
    expect(":iframe input[type=file]").toHaveAttribute("multiple");
    await contains(":iframe .s_website_form_input").click();
    await contains(".options-container div[data-action-id='setMultipleFiles'] input").edit("1");
    expect(":iframe input[type=file]").toHaveAttribute("data-max-files-number", "1");
    expect(":iframe input[type=file]").not.toHaveAttribute("multiple");
});

test("Last list entry cannot be removed", async () => {
    onRpc("get_authorized_fields", () => ({}));
    await setupWebsiteBuilder(`
<section class="s_website_form" data-vcss="001" data-snippet="s_website_form" data-name="Form">
    <form data-model_name="mail.mail">
        <div class="s_website_form_rows">
			<div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="one2many">
			    <div class="row s_col_no_resize s_col_no_bgcolor">
			        <label class="col-sm-auto s_website_form_label" style="width: 200px" for="ofwe8fyqws37">
			            <span class="s_website_form_label_content">Custom Text</span>
			        </label>
			        <div class="col-sm">
			            <div class="row s_col_no_resize s_col_no_bgcolor s_website_form_multiple" data-name="Custom Text" data-display="horizontal">
			                <div class="checkbox col-12 col-lg-4 col-md-6">
			                    <div class="form-check">
			                        <input type="checkbox" class="s_website_form_input form-check-input" id="ofwe8fyqws370" name="Custom Text" value="Option 1" data-fill-with="undefined">
			                        <label class="form-check-label s_website_form_check_label" for="ofwe8fyqws370">Option 1</label>
			                    </div>
			                </div>
			                <div class="checkbox col-12 col-lg-4 col-md-6">
			                    <div class="form-check">
			                        <input type="checkbox" class="s_website_form_input form-check-input" id="ofwe8fyqws371" name="Custom Text" value="Option 2">
			                        <label class="form-check-label s_website_form_check_label" for="ofwe8fyqws371">Option 2</label>
			                    </div>
			                </div>
			                <div class="checkbox col-12 col-lg-4 col-md-6">
			                    <div class="form-check">
			                        <input type="checkbox" class="s_website_form_input form-check-input" id="ofwe8fyqws372" name="Custom Text" value="Option 3">
			                        <label class="form-check-label s_website_form_check_label" for="ofwe8fyqws372">Option 3</label>
			                    </div>
			                </div>
			            </div>
			        </div>
			    </div>
            </div>
	    </div>
    </form>
</section>
        `);
    await contains(":iframe .s_website_form_field").click();
    expect(".options-container .builder_list_remove_item").toHaveCount(3);
    await contains(
        ".options-container .o_row_draggable:has(input[data-id='0']) .builder_list_remove_item"
    ).click();
    expect(".options-container .builder_list_remove_item").toHaveCount(2);
    await contains(
        ".options-container .o_row_draggable:has(input[data-id='1']) .builder_list_remove_item"
    ).click();
    expect(".options-container .builder_list_remove_item").toHaveCount(0);
    await contains(".options-container .builder_list_add_item").click();
    expect(".options-container .builder_list_remove_item").toHaveCount(2);
});

test("Form using the Outgoing Mails model includes hidden email_to field", async () => {
    await setupWebsiteBuilder(
        `<section class="s_website_form">
            <form data-model_name="mail.mail">
                <div class="s_website_form_submit">
                    <div class="s_website_form_label"/>
                    <a>Submit</a>
                </div>
            </form>
        </section>`
    );

    await contains(":iframe section").click();
    await contains("div:has(>span:contains('Action')) + div button").click();
    await contains("div.o-dropdown-item:contains('Send an E-mail')").click();

    expect(":iframe input[type='hidden'][name='email_to']").toHaveCount(1);
    expect(":iframe input[type='hidden'][name='email_to']").toHaveValue("info@yourcompany.example.com");
});

test("Label falls back to default value (data-translated-name) when removed", async () => {
    onRpc("get_authorized_fields", () => ({}));
    await setupWebsiteBuilder(
        `<section class="s_website_form" data-snippet="s_website_form" data-name="Form">
            <div class="container-fluid">
            <form action="/website/form/" method="post" class="o_mark_required" data-model_name="mail.mail">
                <div class="s_website_form_rows">
                    <div data-name="Field" data-translated-name="Default value" class="s_website_form_field s_website_form_required" data-type="text">
                        <div class="row">
                            <label class="s_website_form_label" for="oyeqnysxh10b">
                                <span class="s_website_form_label_content">My Field</span>
                            </label>
                        <select class="form-select s_website_form_input" required="" id="oyeqnysxh10b" name="field" />
                        </div>
                    </div>
                </div>
            </form>
            </div>
        </section>`
    );

    await contains(":iframe section span:contains('My Field')").click();
    await contains("[data-action-id='setLabelText'] input").click();
    expect("[data-action-id='setLabelText'] input").toHaveValue("My Field");
    await edit("");
    await press("Tab");
    expect("[data-action-id='setLabelText'] input").toHaveValue("Default value");
    expect(":iframe section [data-translated-name='Default value'] label").toHaveText(
        "Default value"
    );
});

test("Checkbox default value option stays visible when changing label position", async () => {
    onRpc("get_authorized_fields", () => ({}));
    await setupWebsiteBuilder(
        `<section class="s_website_form" data-snippet="s_website_form" data-name="Form">
            <div class="container-fluid">
                <form action="/website/form/" method="post" class="o_mark_required" data-model_name="mail.mail">
                    <div class="s_website_form_rows">
                        <div data-name="Field" class="s_website_form_field s_website_form_custom" data-type="boolean">
                            <label class="s_website_form_label" for="opftfejmju">
                                <span class="s_website_form_label_content">My Field</span>
                            </label>
                            <div class="form-check">
                                <input type="checkbox" value="Yes" class="s_website_form_input form-check-input" name="My field" id="opftfejmju">
                            </div>
                        </div>
                    </div>
                </form>
            </div>
        </section>`
    );

    await contains(":iframe section span:contains('My Field')").click();
    expect("[data-attribute-action='checked']").toHaveCount(1);
    await contains("[data-action-value='right']").click();
    expect("[data-attribute-action='checked']").toHaveCount(1);
});

test("Option list input editing is disabled for non-custom forms", async () => {
    onRpc("get_authorized_fields", () => ({}));
    const { getEditor } = await setupWebsiteBuilder(
        `<section class="s_website_form"><form data-model_name="mail.mail">
            <div data-name="Field" class="s_website_form_field mb-3 col-12" data-type="many2one">
                <div class="row s_col_no_resize s_col_no_bgcolor">
                    <label class="col-form-label col-sm-auto s_website_form_label" for="ozp7023vqhe">
                        <span class="s_website_form_label_content">Selection Field</span>
                    </label>
                    <div class="col-sm">
                        <select class="form-select s_website_form_input" name="Phone Number" id="ozp7023vqhe">
                            <option id="ozp7023vqhe0" value="Option 1">Option 1</option>
                            <option id="ozp7023vqhe1" value="Option 2">Option 2</option>
                            <option id="ozp7023vqhe2" value="Option 3">Option 3</option>
                        </select>
                    </div>
                </div>
            </div>
            <div class="s_website_form_submit">
                <div class="s_website_form_label"/>
                <a>Submit</a>
            </div>
        </form></section>`
    );
    getEditor();
    await contains(":iframe .s_website_form_field").click();
    expect(".options-container[data-container-title='Field'] .we-bg-options-container").toHaveCount(1);

    const inputs = [...document.querySelectorAll('.hb-row')]
        .find(el => el.textContent.includes('Option List'))
        .querySelectorAll('.o-hb-input-base');
    expect([...inputs].every(input => input.disabled)).toBe(true);
});

test("Option list input editing is enabled for custom forms", async () => {
    onRpc("get_authorized_fields", () => ({}));
    const { getEditor } = await setupWebsiteBuilder(
        `<section class="s_website_form"><form data-model_name="mail.mail">
            <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="many2one">
                <div class="row s_col_no_resize s_col_no_bgcolor">
                    <label class="col-form-label col-sm-auto s_website_form_label" for="ozp7023vqhe">
                        <span class="s_website_form_label_content">Selection Field</span>
                    </label>
                    <div class="col-sm">
                        <select class="form-select s_website_form_input" name="Phone Number" id="ozp7023vqhe">
                            <option id="ozp7023vqhe0" value="Option 1">Option 1</option>
                            <option id="ozp7023vqhe1" value="Option 2">Option 2</option>
                            <option id="ozp7023vqhe2" value="Option 3">Option 3</option>
                        </select>
                    </div>
                </div>
            </div>
            <div class="s_website_form_submit">
                <div class="s_website_form_label"/>
                <a>Submit</a>
            </div>
        </form></section>`
    );
    getEditor();
    await contains(":iframe .s_website_form_field").click();
    expect(".options-container[data-container-title='Field'] .we-bg-options-container").toHaveCount(1);

    const inputs = [...document.querySelectorAll('.hb-row')]
        .find(el => el.textContent.includes('Option List'))
        .querySelectorAll('.o-hb-input-base');
    expect([...inputs].every(input => input.disabled)).toBe(false);
});

test("Changing field type removes data-fill-with attribute", async () => {
    onRpc("get_authorized_fields", () => ({
        cc: {
            name: "cc",
            relation: "res.partner",
            string: "CC",
            type: "char",
        },
    }));

    await setupWebsiteBuilder(`
        <form data-model_name="mail.mail">
            <div class="s_website_form_field" data-type="char">
                <label class="s_website_form_label" for="field">
                    <span class="s_website_form_label_content">Company</span>
                </label>
                <input id="field" class="s_website_form_input" type="text" data-fill-with="commercial_company_name"/>
            </div>
            <div class="s_website_form_field" data-type="char">
                <label class="s_website_form_label" for="field1">
                    <span class="s_website_form_label_content">Phone Number</span>
                </label>
                <input id="field1" class="s_website_form_input" type="tel" data-fill-with="phone"/>
            </div>
        </form>
    `);

    // Change the field type to custom field.
    await contains(":iframe input[type='text'][data-fill-with='commercial_company_name']").click();
    await contains(".hb-row[data-label='Type'] button.o-hb-select-toggle").click();
    await contains(".o_popover [data-action-value='email']").click();
    expect(":iframe input[type='email']").not.toHaveAttribute("data-fill-with");

    // Change the field type to existing field.
    await contains(":iframe input[type='tel'][data-fill-with='phone']").click();
    await contains(".hb-row[data-label='Type'] button.o-hb-select-toggle").click();
    await contains(".o_popover [data-action-value='cc']").click();
    expect(":iframe input[name='cc']").not.toHaveAttribute("data-fill-with");
});

test("Changing field type from date to datetime removes value property (and attribute)", async () => {
    onRpc("get_authorized_fields", () => ({}));

    await setupWebsiteBuilder(`
        <form class="s_website_form" data-model_name="mail.mail">
            <div class="s_website_form_field" data-type="date">
                <label class="s_website_form_label" for="field">
                    <span class="s_website_form_label_content">Date</span>
                </label>
                <div class="s_website_form_date">
                    <input id="field" class="datetimepicker-input s_website_form_input" type="text"/>
                </div>
            </div>
        </form>
    `);

    // Set a default date.
    await contains(":iframe input#field").click();
    await contains(".hb-row[data-label='Default Value'] input").fill("08/20/2026");

    expect(":iframe input#field").toHaveAttribute("value", "1787180400");
    expect(":iframe input#field").toHaveProperty("value", "08/20/2026");

    await contains(".hb-row[data-label='Type'] button.o-hb-select-toggle").click();
    await contains(".o_popover [data-action-value='datetime']").click();

    expect(":iframe input#field").toHaveAttribute("value", "");
    expect(":iframe input#field").toHaveProperty("value", "");
});

test("Changing the type of a field drops its requirement rule", async () => {
    onRpc("get_authorized_fields", () => ({
        x_flag: { name: "x_flag", string: "Flag", type: "boolean" },
    }));

    await setupWebsiteBuilder(`
        <form class="s_website_form" data-model_name="mail.mail">
            <div class="s_website_form_field s_website_form_custom" data-type="char"
                data-requirement-comparator="substring" data-requirement-condition="abc"
                data-custom-error="true" data-error-message="Must contain abc">
                <label class="s_website_form_label" for="field">
                    <span class="s_website_form_label_content">Text</span>
                </label>
                <input id="field" type="text" class="form-control s_website_form_input" name="Text"/>
            </div>
        </form>
    `);

    await contains(":iframe input#field").click();
    expect(".hb-row[data-label='Requirement']").toHaveCount(1);

    await contains(".hb-row[data-label='Type'] button.o-hb-select-toggle").click();
    await contains(".o_popover [data-action-value='x_flag']").click();
    expect(":iframe .s_website_form_field").toHaveAttribute("data-type", "boolean");
    expect(".hb-row[data-label='Requirement']").toHaveCount(0);
    for (const attribute of [
        "data-requirement-comparator",
        "data-requirement-condition",
        "data-custom-error",
        "data-error-message",
    ]) {
        expect(":iframe .s_website_form_field").not.toHaveAttribute(attribute);
    }
});

test("Don't crash when current form model is not allowed", async () => {
    onRpc("get_authorized_fields", () => ({}));

    // Set one form model to still see the dropdown while not being the default
    // current form model.
    patchWithCleanup(webModels.IrModel.prototype, {
        get_compatible_form_models() {
            return [
                {
                    id: 687,
                    model: "hr.applicant",
                    name: "Applicant",
                    website_form_label: "Apply for a Job",
                    website_form_key: "apply_job",
                },
            ];
        },
    });

    await setupWebsiteBuilderWithSnippet("s_website_form");
    await contains(":iframe .s_website_form_field").click();
    await contains("[data-label='Action'] button:contains('None')").click();
    await contains("[data-action-id='selectAction']:contains('Apply for a Job')").click();
});
