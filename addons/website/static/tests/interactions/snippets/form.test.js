import { setupInteractionWhiteList, startInteractions } from "@web/../tests/public/helpers";

import { describe, expect, test } from "@odoo/hoot";
import {
    animationFrame,
    clear,
    click,
    fill,
    queryOne,
    select,
    setInputFiles,
    edit,
} from "@odoo/hoot-dom";
import { advanceTime, mockDate, runAllTimers } from "@odoo/hoot-mock";

import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { startInteractionsWithSnippet } from "../helpers";

setupInteractionWhiteList(["website.form", "website.post_link", "website.form.add_other_option"]);

describe.current.tags("interaction_dev");

function checkField(inputEl, isVisible, hasError) {
    const fieldEl = inputEl.closest(".s_website_form_field");
    isVisible ? expect(fieldEl).not.toHaveClass("d-none") : expect(fieldEl).toHaveClass("d-none");
    // Inputs required for the model are never disabled.
    if (!fieldEl.matches(".s_website_form_model_required")) {
        isVisible ? expect(inputEl).toBeEnabled() : expect(inputEl).not.toBeEnabled();
    }
    hasError
        ? expect(inputEl).toHaveClass("is-invalid")
        : expect(inputEl).not.toHaveClass("is-invalid");
    hasError
        ? expect(fieldEl).toHaveClass("o_has_error")
        : expect(fieldEl).not.toHaveClass("o_has_error");
}

async function fillAndSubmitForm(el, value) {
    await click(el);
    await edit(value);
    await runAllTimers();
    await click("a.s_website_form_send");
}

/**
 * Makes the field of `inputName` visible only if `dependency` is set.
 */
function setVisibilityDependency(html, inputName, dependency) {
    const fieldEl = html.querySelector(`[name="${inputName}"]`).closest(".s_website_form_field");
    fieldEl.classList.add("s_website_form_field_hidden_if", "d-none");
    Object.assign(fieldEl.dataset, {
        visibilityDependency: dependency,
        visibilityComparator: "set",
    });
}

function startFormInteractions() {
    return startInteractionsWithSnippet("s_website_form", {
        processHTML: (html) => {
            setVisibilityDependency(html, "subject", "email_from");
            setVisibilityDependency(html, "description", "subject");
        },
    });
}

const formWithRestrictedFieldsTemplate = /* html */ `
    <div id="wrapwrap">
        <section class="s_website_form pt16 pb16" data-vcss="001" data-snippet="s_website_form" data-name="Form">
            <div class="container-fluid">
                <form action="/website/form/" method="post" enctype="multipart/form-data" class="o_mark_required" data-mark="*" data-pre-fill="true" data-model_name="mail.mail" data-success-mode="redirect" data-success-page="/contactus-thank-you">
                    <div class="s_website_form_rows row s_col_no_bgcolor">
                        <div data-name="Field" data-requirement-comparator="substring" data-requirement-condition="[{&quot;requirement_text&quot;:&quot;hello&quot;,&quot;_id&quot;:&quot;0&quot;,&quot;id&quot;:&quot;hello&quot;},{&quot;requirement_text&quot;:&quot;noway&quot;,&quot;_id&quot;:&quot;1&quot;,&quot;id&quot;:&quot;noway&quot;}]" data-error-message="This field must contain one of the keyword(s): 'hello and noway'" class="s_website_form_field mb-3 col-12 s_website_form_custom s_website_form_required" data-type="char">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="o5vq2ntfwjaw">
                                    <span class="s_website_form_label_content">Your Name</span>
                                    <span class="s_website_form_mark">  *</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input" type="text" name="name" required="" placeholder="" id="o5vq2ntfwjaw" data-fill-with="name">
                                </div>
                            </div>
                        </div>
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_model_required" data-type="email" data-requirement-comparator="domain" data-requirement-condition="[{&quot;requirement_text&quot;:&quot;gmail.com&quot;,&quot;_id&quot;:&quot;0&quot;,&quot;id&quot;:&quot;gmail.com&quot;},{&quot;requirement_text&quot;:&quot;icloud.com&quot;,&quot;_id&quot;:&quot;1&quot;,&quot;id&quot;:&quot;icloud.com&quot;}]" data-error-message="This field must have one of these email domain(s): gmail.com and icloud.com.">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="odfcbsocir26">
                                    <span class="s_website_form_label_content">Your Email</span>
                                    <span class="s_website_form_mark">  *</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input" type="email" name="email_from" required="" placeholder="" id="odfcbsocir26" data-fill-with="email">
                                </div>
                            </div>
                        </div>
                        <div data-name="Field" data-requirement-comparator="!substring" data-requirement-condition="[{&quot;requirement_text&quot;:&quot;football&quot;,&quot;_id&quot;:&quot;0&quot;,&quot;id&quot;:&quot;football&quot;},{&quot;requirement_text&quot;:&quot;cricket&quot;,&quot;_id&quot;:&quot;1&quot;,&quot;id&quot;:&quot;cricket&quot;}]" data-error-message="This field must not include the keyword(s): 'football and cricket'" class="s_website_form_field mb-3 col-12 s_website_form_model_required" data-type="char">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="ogrut2y7e6ld">
                                    <span class="s_website_form_label_content">Subject</span>
                                    <span class="s_website_form_mark">  *</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input" type="text" name="subject" required="" value="" placeholder="" id="ogrut2y7e6ld" data-fill-with="undefined">
                                </div>
                            </div>
                        </div>
                        <div class="mb-0 py-2 col-12 s_website_form_submit text-end s_website_form_no_submit_label" data-name="Submit Button">
                            <div style="width: 200px;" class="s_website_form_label"></div>
                            <span id="s_website_form_result"></span>
                            <a href="#" role="button" class="btn btn-primary s_website_form_send">Submit</a>
                        </div>
                    </div>
                </form>
            </div>
        </section>
    </div>
`;

const formWithCharacterLimitRuleTemplate = /* html */ `
    <div id="wrapwrap">
        <section class="s_website_form pt16 pb16" data-vcss="001" data-snippet="s_website_form" data-name="Form">
            <div class="container-fluid">
                <form action="/website/form/" method="post" enctype="multipart/form-data" class="o_mark_required" data-mark="*" data-pre-fill="true" data-model_name="mail.mail" data-success-mode="redirect" data-success-page="/contactus-thank-you">
                    <div class="s_website_form_rows row s_col_no_bgcolor">
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom s_website_form_required" data-type="char">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="ok0ney2v8rwf">
                                    <span class="s_website_form_label_content">Your Name</span>
                                    <span class="s_website_form_mark"> *</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input" type="text" name="name" required="" value="" placeholder="" id="ok0ney2v8rwf" data-fill-with="name" maxlength="21" minlength="6">
                                </div>
                            </div>
                        </div>
                        <div class="mb-0 py-2 col-12 s_website_form_submit text-end s_website_form_no_submit_label" data-name="Submit Button">
                            <div style="width: 200px;" class="s_website_form_label"></div>
                            <span id="s_website_form_result"></span>
                            <a href="#" role="button" class="btn btn-primary s_website_form_send">Submit</a>
                        </div>
                    </div>
                </form>
            </div>
        </section>
    </div>
`;

const formWithRestrictedFileTypesTemplate = /* html */ `  
    <div id="wrapwrap">
        <section class="s_website_form pt16 pb16" data-vcss="001" data-snippet="s_website_form" data-name="Form">
            <div class="container-fluid">
                <form action="/website/form/" method="post" enctype="multipart/form-data" class="o_mark_required" data-mark="*" data-pre-fill="true" data-model_name="mail.mail" data-success-mode="redirect" data-success-page="/contactus-thank-you">
                    <div class="s_website_form_rows row s_col_no_bgcolor">
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_model_required" data-type="email">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="ooas5l5yuhg">
                                    <span class="s_website_form_label_content">Your Email</span>
                                    <span class="s_website_form_mark"> *</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input" type="email" name="email_from" required="" value="" placeholder="" id="ooas5l5yuhg" data-fill-with="email">
                                </div>
                            </div>
                        </div>
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="binary">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="onfhvm7weawe">
                                    <span class="s_website_form_label_content">Photo</span>
                                </label>
                                <div class="col-sm">
                                    <div class="o_files_zone row gx-1"></div>
                                    <input type="file" class="form-control s_website_form_input" name="photo" id="onfhvm7weawe" data-max-files-number="1" data-max-file-size="64" data-fill-with="undefined" accept="image/*">
                                    <div class="s_website_form_field_description small form-text text-muted">
                                        Describe your field here.
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div class="mb-0 py-2 col-12 s_website_form_submit text-end s_website_form_no_submit_label" data-name="Submit Button">
                            <div style="width: 200px;" class="s_website_form_label"></div>
                            <span id="s_website_form_result"></span>
                            <a href="#" role="button" class="btn btn-primary s_website_form_send">Submit</a>
                        </div>
                    </div>
                </form>
            </div>
        </section>
    </div>
`;

function createFileUploadForm(maxFiles = 1) {
    return `
        <div id="wrapwrap">
            <section class="s_website_form" data-vcss="001" data-snippet="s_website_form" data-name="Form">
                <div class="container-fluid">
                    <form action="/website/form/" method="post" enctype="multipart/form-data"
                          class="o_mark_required" data-mark="*" data-pre-fill="true"
                          data-model_name="mail.mail" data-success-mode="redirect"
                          data-success-page="/contactus-thank-you">
                        <div class="s_website_form_rows row s_col_no_bgcolor">
                            <div data-name="Field" class="s_website_form_field mb-3 col-12
                                s_website_form_custom s_website_form_required pb0 o_colored_level"
                                data-type="binary">
                                <div class="row s_col_no_resize s_col_no_bgcolor">
                                    <label class="col-sm-auto s_website_form_label" style="width: 200px" for="o3xe8o85w0ct">
                                        <span class="s_website_form_label_content">File Upload</span>
                                        <span class="s_website_form_mark">*</span>
                                    </label>
                                    <div class="col-sm">
                                        <div class="o_files_zone row gx-1"></div>
                                        <input type="file" class="form-control s_website_form_input"
                                            name="File Upload" required id="o3xe8o85w0ct"
                                           ${
                                               maxFiles > 1 ? "multiple" : ""
                                           } data-max-files-number="${maxFiles}" data-max-file-size="64">
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div class="s_website_form_submit">
                            <div class="s_website_form_label"/>
                            <a>Submit</a>
                        </div>
                    </form>
                </div>
            </section>
        </div>
    `;
}

const formWithVisibilityRulesTemplate = /* html */ `
    <div id="wrapwrap">
        <section class="s_website_form pt16 pb16" data-vcss="001" data-snippet="s_website_form" data-name="Form">
            <div class="container-fluid">
                <form action="/website/form/" method="post" enctype="multipart/form-data" class="o_mark_required" data-mark="*" data-pre-fill="true" data-model_name="mail.mail" data-success-mode="redirect" data-success-page="/contactus-thank-you">
                    <div class="s_website_form_rows row s_col_no_bgcolor">
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_dnone">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px">
                                    <span class="s_website_form_label_content"></span>
                                </label>
                                <div class="col-sm">
                                    <input type="hidden" class="form-control s_website_form_input o_translatable_attribute" name="email_to" value="info@yourcompany.example.com">
                                    <input type="hidden" value="1239f1d1c0d16680501b9974762f153fa21f4fb29aeb982c9b888f22d49cb56e" class="form-control s_website_form_input s_website_form_custom o_translatable_attribute" name="website_form_signature">
                                </div>
                            </div>
                        </div>
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_model_required" data-type="email">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="oub62hlfgjwf">
                                    <span class="s_website_form_label_content">Your Email</span>
                                    <span class="s_website_form_mark"> *</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input o_translatable_attribute" type="email" name="email_from" required="" data-fill-with="email" id="oub62hlfgjwf">
                                </div>
                            </div>
                        </div>
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_model_required" data-type="char">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="oqsf4m51acj">
                                    <span class="s_website_form_label_content">Subject</span>
                                    <span class="s_website_form_mark"> *</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input o_translatable_attribute" type="text" name="subject" required="" id="oqsf4m51acj">
                                </div>
                            </div>
                        </div>
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="char">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="oea48nwznnp">
                                    <span class="s_website_form_label_content">FieldA</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input o_translatable_attribute" type="text" name="FieldA" id="oea48nwznnp">
                                </div>
                            </div>
                        </div>
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom s_website_form_field_hidden_if d-none" data-type="char" data-visibility-dependency="FieldA" data-visibility-comparator="equal" data-visibility-condition="foo">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="o42sfafdr6r9">
                                    <span class="s_website_form_label_content">FieldB</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input o_translatable_attribute" type="text" name="FieldB" id="o42sfafdr6r9" disabled="disabled">
                                </div>
                            </div>
                        </div>
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom s_website_form_field_hidden_if d-none" data-type="char" data-visibility-dependency="FieldB" data-visibility-comparator="equal" data-visibility-condition="foo">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="onhykjagdxb">
                                    <span class="s_website_form_label_content">FieldC</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input o_translatable_attribute" type="text" name="FieldC" id="onhykjagdxb" disabled="disabled">
                                </div>
                            </div>
                        </div>
                        <div class="mb-0 py-2 col-12 s_website_form_submit text-end s_website_form_no_submit_label" data-name="Submit Button">
                            <div style="width: 200px;" class="s_website_form_label"></div>
                            <span id="s_website_form_result"></span>
                            <a href="#" role="button" class="btn btn-primary s_website_form_send">Submit</a>
                        </div>
                    </div>
                </form>
            </div>
        </section>
    </div>
`;

const formTemplateWithRadioAndSelect = /* html */ `
    <div id="wrapwrap">
        <section class="s_website_form">
            <form action="/website/form/" method="post" enctype="multipart/form-data" class="o_mark_required" data-model_name="mail.mail">
                <div data-name="Field" class="s_website_form_field">
                    <input class="form-control s_website_form_input" type="email" name="email_from" id="o15u8g10ugoy">
                </div>
                <div data-name="Field" class="s_website_form_field">
                    <input class="form-control s_website_form_input" type="text" name="subject" id="o7r4gf8heilh">
                </div>
                <div data-name="Field" class="s_website_form_field s_website_form_custom s_website_form_field_hidden_if d-none" data-type="selection" data-other-option-allowed="true" data-other-option-label="Other" data-other-option-placeholder="Other option... (radio)" data-visibility-dependency="subject" data-visibility-comparator="set">
                    <div class="row s_website_form_multiple" data-name="Radio Button">
                        <div class="form-check">
                            <input type="radio" class="s_website_form_input form-check-input" id="obd2szn9ilqn0" name="Radio Button" value="Option 1" required="">
                            <label class="form-check-label s_website_form_check_label" for="obd2szn9ilqn0">Option 1</label>
                        </div>
                    </div>
                </div>
                <div data-name="Field" class="s_website_form_field s_website_form_custom" data-type="many2one" data-other-option-allowed="true" data-other-option-label="Other" data-other-option-placeholder="Other option... (select)">
                    <select class="form-select s_website_form_input" name="Select" required="" id="oo7t6wykitto">
                        <option id="oo7t6wykitto0" value="Option 1" selected>Option 1</option>
                    </select>
                </div>
                <div class="s_website_form_submit">
                    <span id="s_website_form_result"></span>
                    <a href="#" role="button" class="btn btn-primary s_website_form_send" contenteditable="true">Submit</a>
                </div>
            </form>
        </section>
    </div>
`;

// TODO Split in distinct tests.

test("form checks fields", async () => {
    const { core } = await startFormInteractions();
    expect(core.interactions).toHaveLength(1);
    expect(queryOne("form input[name=name]")).toHaveValue("Mitchell Admin");
    expect(queryOne("form input[name=email_from]")).toHaveValue("");
    expect(queryOne("form input[name=subject]")).not.toBe(undefined);
    expect(queryOne("form textarea[name=description]")).not.toBe(undefined);
    expect(queryOne("form a.s_website_form_send")).not.toBe(undefined);
});

test("(name) form checks conditions and should focus the first invalid field on submit", async () => {
    await startFormInteractions();
    const nameEl = queryOne("input[name=name]");

    checkField(nameEl, true, false);
    // Submit
    await click("a.s_website_form_send");
    checkField(nameEl, true, false);
    // Fill mail
    expect("input[name=email_from]").toBeFocused();
    await fill("a@b.com");
    await advanceTime(400); // Debounce delay.
    checkField(nameEl, true, false);
    // Submit
    await click("a.s_website_form_send");
    checkField(nameEl, true, false);
    // Fill subject
    expect("input[name=subject]").toBeFocused();
    await fill("Subject");
    await advanceTime(400); // Debounce delay.
    checkField(nameEl, true, false);
    // Submit
    await click("a.s_website_form_send");
    checkField(nameEl, true, false);
    // Fill question
    expect("textarea[name=description]").toBeFocused();
    await fill("Question");
    await advanceTime(400); // Debounce delay.
    checkField(nameEl, true, false);
    // Submit
    onRpc("/website/form/mail.mail", async () => ({}));
    await click("a.s_website_form_send");
    checkField(nameEl, true, false);
});

test("max file upload limit = 1", async () => {
    const fileUploadForm = createFileUploadForm();
    await startInteractions(fileUploadForm);
    const file = new File(["fake_file"], "fake_file.pdf", { type: "application/pdf" });
    await contains(".s_website_form input[type='file']").click();
    await setInputFiles([file]);
    await animationFrame();
    expect(".o_add_files_button").toHaveValue("Replace File");
});

test("max file upload limit > 1", async () => {
    const fileUploadFormMultiple = createFileUploadForm(10);
    await startInteractions(fileUploadFormMultiple);
    const file = new File(["fake_file"], "fake_file.pdf", { type: "application/pdf" });
    await contains(".s_website_form input[type='file']").click();
    await setInputFiles([file]);
    await animationFrame();
    expect(".o_add_files_button").toHaveValue("Add Files");
});

test("(mail) form checks conditions", async () => {
    await startFormInteractions();
    const mailEl = queryOne("input[name=email_from]");

    checkField(mailEl, true, false);
    // Submit
    await click("a.s_website_form_send");
    checkField(mailEl, true, true);
    // Fill mail
    await click("input[name=email_from]");
    await fill("a@b.com");
    await advanceTime(400); // Debounce delay.
    checkField(mailEl, true, true);
    // Submit
    await click("a.s_website_form_send");
    checkField(mailEl, true, false);
    // Fill subject
    await click("input[name=subject]");
    await fill("Subject");
    await advanceTime(400); // Debounce delay.
    checkField(mailEl, true, false);
    // Submit
    await click("a.s_website_form_send");
    checkField(mailEl, true, false);
    // Fill question
    await click("textarea[name=description]");
    await fill("Question");
    await advanceTime(400); // Debounce delay.
    checkField(mailEl, true, false);
    // Submit
    onRpc("/website/form/mail.mail", async () => ({}));
    await click("a.s_website_form_send");
    checkField(mailEl, true, false);
});

test("(subject) form checks conditions", async () => {
    await startFormInteractions();
    const subjectEl = queryOne("input[name=subject]");

    checkField(subjectEl, false, false);
    // Submit
    await click("a.s_website_form_send");
    checkField(subjectEl, false, true);
    // Fill mail
    await click("input[name=email_from]");
    await fill("a@b.com");
    await advanceTime(400); // Debounce delay.
    checkField(subjectEl, true, true);
    // Submit
    await click("a.s_website_form_send");
    checkField(subjectEl, true, true);
    // Fill subject
    await click("input[name=subject]");
    await fill("Subject");
    await advanceTime(400); // Debounce delay.
    checkField(subjectEl, true, true);
    // Submit
    await click("a.s_website_form_send");
    checkField(subjectEl, true, false);
    // Fill question
    await click("textarea[name=description]");
    await fill("Question");
    await advanceTime(400); // Debounce delay.
    checkField(subjectEl, true, false);
    // Submit
    onRpc("/website/form/mail.mail", async () => ({}));
    await click("a.s_website_form_send");
    checkField(subjectEl, true, false);
});

test("(question) form checks conditions", async () => {
    await startFormInteractions();
    const questionEl = queryOne("textarea[name=description]");

    checkField(questionEl, false, false);
    // Submit
    await click("a.s_website_form_send");
    checkField(questionEl, false, false);
    // Fill mail
    await click("input[name=email_from]");
    await fill("a@b.com");
    await advanceTime(400); // Debounce delay.
    checkField(questionEl, false, false);
    // Submit
    await click("a.s_website_form_send");
    checkField(questionEl, false, false);
    // Fill subject
    await click("input[name=subject]");
    await fill("Subject");
    await advanceTime(400); // Debounce delay.
    checkField(questionEl, true, false);
    // Submit
    await click("a.s_website_form_send");
    checkField(questionEl, true, true);
    // Fill question
    await click("textarea[name=description]");
    await fill("Question");
    await advanceTime(400); // Debounce delay.
    checkField(questionEl, true, true);
    // Submit
    onRpc("/website/form/mail.mail", async () => ({}));
    await click("a.s_website_form_send");
    checkField(questionEl, true, false);
});

test("(rpc) form checks conditions", async () => {
    await startFormInteractions();

    // Fill mail
    await click("input[name=email_from]");
    await fill("a@b.com");
    await advanceTime(400); // Debounce delay.

    // Fill subject
    await click("input[name=subject]");
    await fill("Subject");
    await advanceTime(400); // Debounce delay.

    // Fill question
    await click("textarea[name=description]");
    await fill("Question");
    await advanceTime(400); // Debounce delay.

    let rpcCheck = false;
    const rpcDone = Promise.withResolvers();
    onRpc("/website/form/mail.mail", async (args) => {
        rpcCheck = true;
        rpcDone.resolve();
        return {};
    });
    await click("a.s_website_form_send");
    await rpcDone.promise;
    expect(rpcCheck).toBe(true);
});

test("form submit result cleaned but not removed on stop", async () => {
    const { core } = await startFormInteractions();
    expect(core.interactions).toHaveLength(1);
    expect(queryOne("#s_website_form_result").children.length).toEqual(0);
    await click("a.s_website_form_send");
    expect(queryOne("#s_website_form_result").children.length).toEqual(1);
    core.stopInteractions();
    expect(queryOne("#s_website_form_result").children.length).toEqual(0);
});

function formWithVisibilityRulesOnCheckbox(condition) {
    return `
        <section class="s_website_form">
            <form data-model_name="mail.mail">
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
                <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom s_website_form_field_hidden_if d-none" data-type="char" data-visibility-dependency="Custom Text" data-visibility-condition='["Option 1","Option 2"]' data-visibility-comparator="${condition}">
                    <div class="row s_col_no_resize s_col_no_bgcolor">
                        <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="second">
                            <span class="s_website_form_label_content">b</span>
                        </label>
                        <div class="col-sm">
                            <input class="form-control s_website_form_input" type="text" name="b" id="second"/>
                        </div>
                    </div>
                </div>
            </form>
        </section>
    `;
}

test("contains conditional visibility(multiple checkbox)", async () => {
    const { core } = await startInteractions(formWithVisibilityRulesOnCheckbox("contains"));
    const fieldB = ".s_website_form_field:has(input[name=b])";
    expect(core.interactions).toHaveLength(1);
    expect(fieldB).not.toBeVisible();

    await contains("input[value='Option 3']").click();
    await advanceTime(400); // Debounce delay.
    expect(fieldB).not.toBeVisible();

    await contains("input[value='Option 2']").click();
    await advanceTime(400); // Debounce delay.
    expect(fieldB).toBeVisible();

    await contains("input[value='Option 1']").click();
    await advanceTime(400); // Debounce delay.
    expect(fieldB).toBeVisible();
});

test("does't contains conditional visibility(multiple checkbox)", async () => {
    const { core } = await startInteractions(formWithVisibilityRulesOnCheckbox("!contains"));
    const fieldB = ".s_website_form_field:has(input[name=b])";
    expect(core.interactions).toHaveLength(1);
    expect(fieldB).toBeVisible();

    await contains("input[value='Option 3']").click();
    await advanceTime(400); // Debounce delay.
    expect(fieldB).toBeVisible();

    await contains("input[value='Option 2']").click();
    await advanceTime(400); // Debounce delay.
    expect(fieldB).not.toBeVisible();

    await contains("input[value='Option 1']").click();
    await advanceTime(400); // Debounce delay.
    expect(fieldB).not.toBeVisible();
});

function formWithVisibilityRulesOnText(condition) {
    return `
        <section class="s_website_form">
            <form data-model_name="mail.mail">
                <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="char">
                    <div class="row s_col_no_resize s_col_no_bgcolor">
                        <label class="col-sm-auto s_website_form_label" style="width: 200px" for="ofwe8fyqws37">
                            <span class="s_website_form_label_content">a</span>
                        </label>
                        <div class="col-sm">
                            <input class="form-control s_website_form_input" type="text" name="a" required="1" id="obij2aulqyau"/>
                        </div>
                    </div>
                </div>
                <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom s_website_form_field_hidden_if d-none" data-type="char" data-visibility-dependency="a" data-visibility-condition='test' data-visibility-comparator="${condition}">
                    <div class="row s_col_no_resize s_col_no_bgcolor">
                        <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="second">
                            <span class="s_website_form_label_content">b</span>
                        </label>
                        <div class="col-sm">
                            <input class="form-control s_website_form_input" type="text" name="b" id="second"/>
                        </div>
                    </div>
                </div>
            </form>
        </section>
    `;
}

test("contains conditional visibility(text input)", async () => {
    const { core } = await startInteractions(formWithVisibilityRulesOnText("contains"));
    const fieldB = ".s_website_form_field:has(input[name=b])";
    expect(core.interactions).toHaveLength(1);
    expect(fieldB).not.toBeVisible();

    await contains("input[name=a]").click();
    await fill("something");
    await advanceTime(400); // Debounce delay.
    expect(fieldB).not.toBeVisible();

    await contains("input[name=a]").click();
    await fill("test string");
    await advanceTime(400); // Debounce delay.
    expect(fieldB).toBeVisible();
});

test("doesn't contains conditional visibility(text input)", async () => {
    const { core } = await startInteractions(formWithVisibilityRulesOnText("!contains"));
    const fieldB = ".s_website_form_field:has(input[name=b])";
    expect(core.interactions).toHaveLength(1);
    expect(fieldB).toBeVisible();

    await contains("input[name=a]").click();
    await fill("something");
    await advanceTime(400); // Debounce delay.
    expect(fieldB).toBeVisible();

    await contains("input[name=a]").click();
    await fill("test string");
    await advanceTime(400); // Debounce delay.
    expect(fieldB).not.toBeVisible();
});

test("form prefilled conditional", async () => {
    onRpc("res.users", "read", ({ parent }) => {
        const result = parent();
        result[0].phone = "+1-555-5555";
        return result;
    });

    // Phone number is only visible if name is filled.
    const { core } = await startInteractionsWithSnippet("s_website_form", {
        processHTML: (html) => setVisibilityDependency(html, "phone", "name"),
    });
    expect(core.interactions).toHaveLength(1);
    expect(queryOne("form input[name=name]")).toHaveValue("Mitchell Admin");
    expect(queryOne("form input[name=phone]")).toHaveValue("+1-555-5555");
});

test("form elements chained conditional visibility", async () => {
    await startInteractions(formWithVisibilityRulesTemplate);
    const fieldA = queryOne("input[name=FieldA]");
    const fieldB = queryOne("input[name=FieldB]");
    const fieldC = queryOne("input[name=FieldC]");
    checkField(fieldB, false, false);
    checkField(fieldC, false, false);
    await click(fieldA);
    await fill("foo");
    await advanceTime(400); // Debounce delay.
    checkField(fieldB, true, false);
    checkField(fieldC, false, false);
    await click(fieldB);
    await fill("foo");
    await advanceTime(400); // Debounce delay.
    checkField(fieldB, true, false);
    checkField(fieldC, true, false);
    await click(fieldA);
    await clear();
    await advanceTime(400); // Debounce delay.
    checkField(fieldB, false, false);
    checkField(fieldC, false, false);
    await click(fieldA);
    await fill("foo");
    await advanceTime(400); // Debounce delay.
    checkField(fieldB, true, false);
    checkField(fieldC, true, false);
});

test("should make 'Other' input fields required when 'Other' option is selected", async () => {
    await startInteractions(formTemplateWithRadioAndSelect);
    const selectOtherInputEl = queryOne(".o_other_input[placeholder='Other option... (select)']");
    const radioOtherInputEl = queryOne(".o_other_input[placeholder='Other option... (radio)']");

    await contains("input[name=email_from]").fill("a@b.com");
    // Filling the subject makes the radio field visible.
    await contains("input[name=subject]").fill("Subject");
    await advanceTime(400); // Debounce delay.
    await click(".form-select");
    await select("_other");
    await click(".s_website_form_input[value='_other']");
    await advanceTime(400); // Debounce delay.
    await click("a.s_website_form_send");
    checkField(selectOtherInputEl, true, true);
    checkField(radioOtherInputEl, true, true);

    await contains(selectOtherInputEl).fill("Other option input for select");
    await contains(radioOtherInputEl).fill("Other option input for radio");
    // Wait for the debounced input event to update the form state.
    await advanceTime(400);
    onRpc("/website/form/mail.mail", async (request) => {
        const formData = await request.formData();
        expect(formData.get("Radio Button")).toBe("Other option input for radio");
        expect.step("Valid Radio Value");
        expect(formData.get("Select")).toBe("Other option input for select");
        expect.step("Valid Select Value");
    });
    await click("a.s_website_form_send");
    expect.verifySteps(["Valid Radio Value", "Valid Select Value"]);
});

test("should keep the 'Other' input disabled when hidden", async () => {
    await startInteractions(formTemplateWithRadioAndSelect);
    const radioOtherInputEl = queryOne(".o_other_input[placeholder='Other option... (radio)']");

    // Filling the subject makes the radio field visible.
    await contains("input[name=subject]").fill("Subject");
    await advanceTime(400); // Debounce delay.
    await click(".s_website_form_input[value='_other']");
    await advanceTime(400); // Debounce delay.
    expect(radioOtherInputEl).toBeEnabled();

    await click(".s_website_form_input[value='Option 1']");
    await advanceTime(400); // Debounce delay.
    expect(radioOtherInputEl).not.toBeEnabled();

    // Hide the radio field, then show it back.
    await contains("input[name=subject]").clear();
    await advanceTime(400); // Debounce delay.
    await contains("input[name=subject]").fill("Subject");
    await advanceTime(400); // Debounce delay.
    expect(radioOtherInputEl).not.toBeEnabled();
});

test("check multi value restrictions on email and text fields.", async () => {
    const { core } = await startInteractions(formWithRestrictedFieldsTemplate);
    expect(core.interactions).toHaveLength(1);
    const nameEl = queryOne("input[name=name]");
    const subjectEl = queryOne("input[name=subject]");
    const emailEl = queryOne("input[name=email_from]");
    // Fill name with a value that doesn't meet the requirement.
    await fillAndSubmitForm(nameEl, "John Doe");
    checkField(nameEl, true, true);
    // Fill name with a value that meets the requirement.
    await fillAndSubmitForm(nameEl, "hello world");
    checkField(nameEl, true, false);
    // Fill subject with a value that doesn't meet the requirement.
    await fillAndSubmitForm(subjectEl, "Good game of football");
    checkField(subjectEl, true, true);
    // Fill subject with a value that meets the requirement.
    await fillAndSubmitForm(subjectEl, "This is a long enough subject");
    checkField(subjectEl, true, false);
    // Fill email with a value that doesn't meet the requirement.
    await fillAndSubmitForm(emailEl, "example@yahoo.com");
    checkField(emailEl, true, true);
    // Fill email with a value that meets the requirement.
    await fillAndSubmitForm(emailEl, "example@icloUd.com"); // 'U' to check case insensitivity.
    checkField(emailEl, true, false);
});

test("checks character limit on (name) input fields", async () => {
    const { core } = await startInteractions(formWithCharacterLimitRuleTemplate);
    expect(core.interactions).toHaveLength(1);
    const nameEl = queryOne("input[name=name]");
    // Fill name with a value that doesn't meet the requirement.
    await fillAndSubmitForm(nameEl, "This name is definitely way too long to be accepted");
    checkField(nameEl, true, true);
    // Fill name with a value that meets the requirement.
    await fillAndSubmitForm(nameEl, "Between the limit");
    checkField(nameEl, true, false);
    // Fill name with a value that doesn't meet the requirement.
    await fillAndSubmitForm(nameEl, "short");
    checkField(nameEl, true, true);
});

test("validates file input against allowed filetypes", async () => {
    const { core } = await startInteractions(formWithRestrictedFileTypesTemplate);
    expect(core.interactions).toHaveLength(1);
    const fileEl = queryOne("input[name=photo]");
    // Try to upload a file with a non allowed mimetype.
    const invalidFile = new File(["I am file"], "fake_file.txt", { type: "text/plain" });
    await contains("input[name=photo]").click();
    await setInputFiles([invalidFile]);
    await runAllTimers();
    await click("a.s_website_form_send");
    checkField(fileEl, true, true);
    // Try to upload a file with an allowed mimetype.
    await click(".o_file_delete");
    const validFile = new File(["I am file"], "valid_image.jpeg", { type: "image/jpeg" });
    await contains("input[name=photo]").click();
    await setInputFiles([validFile]);
    await runAllTimers();
    await click("a.s_website_form_send");
    checkField(fileEl, true, false);
});

test("validates a date against today resolved when the form is mounted", async () => {
    mockDate("2025-11-14 12:00:00");
    onRpc("/website/form/mail.mail", async () => ({}));
    await startInteractions(/* html */ `
        <div id="wrapwrap">
            <section class="s_website_form">
                <form action="/website/form/" method="post" data-model_name="mail.mail">
                    <div class="s_website_form_field s_website_form_custom"
                            data-type="date" data-requirement-comparator="after"
                            data-requirement-condition="today">
                        <div class="s_website_form_date input-group date">
                            <input class="form-control datetimepicker-input s_website_form_input"
                                type="text" name="date"/>
                        </div>
                    </div>
                    <div class="s_website_form_submit">
                        <span id="s_website_form_result"></span>
                        <a href="#" role="button" class="s_website_form_send">Submit</a>
                    </div>
                </form>
            </section>
        </div>
    `);
    const dateInputEl = queryOne("input[name='date']");

    await fillAndSubmitForm(dateInputEl, "11/14/2025");
    checkField(dateInputEl, true, true);

    await fillAndSubmitForm(dateInputEl, "11/15/2025");
    checkField(dateInputEl, true, false);
});

test("add aria-invalid to invalid fields", async () => {
    await startFormInteractions();
    const mailEl = queryOne("input[name=email_from]");

    expect(mailEl.getAttribute("aria-invalid")).toBeEmpty();
    expect(mailEl.getAttribute("aria-errormessage")).toBeEmpty();

    // Submit
    await click("a.s_website_form_send");
    expect(mailEl.getAttribute("aria-invalid")).toBe("true");
    const errorMessage = mailEl.getAttribute("aria-errormessage");
    expect(errorMessage).not.toBeEmpty();
    const errorMessageEl = queryOne(`#${errorMessage}`);
    expect(errorMessageEl).toHaveText("Please fill out this field.");
    expect(errorMessageEl).toHaveClass("visually-hidden");

    // Fill mail
    await click("input[name=email_from]");
    await fill("a@b.com");
    await advanceTime(400); // Debounce delay.

    // Submit
    await click("a.s_website_form_send");
    expect(mailEl.getAttribute("aria-invalid")).toBeEmpty();
    expect(mailEl.getAttribute("aria-errormessage")).toBeEmpty();
});

test("add aria-invalid to invalid checkbox fields", async () => {
    const formTemplate = /* html */ `
        <section class="s_website_form">
            <form data-model_name="mail.mail">
                <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom s_website_form_required s_website_form_description_top" data-type="boolean">
                    <div class="row s_col_no_resize s_col_no_bgcolor">
                        <label class="col-sm-auto s_website_form_label" style="width: 200px;" for="o8j0sq77aobs">
                            <span class="s_website_form_label_content">Label</span>
                            <span class="s_website_form_mark"> *</span>
                        </label>
                        <div class="col-sm">
                            <div class="form-check">
                                <input type="checkbox" value="Yes" class="s_website_form_input form-check-input" name="Your Company" required="" id="o8j0sq77aobs">
                            </div>
                            <span class="s_website_form_field_description small form-text text-muted" data-description-mark=" *">Description</span>
                        </div>
                    </div>
                </div>
                <div class="mb-0 py-2 col-12 s_website_form_submit text-end s_website_form_no_submit_label" data-name="Submit Button">
                    <div style="width: 200px;" class="s_website_form_label"></div>
                    <span id="s_website_form_result"></span>
                    <a href="#" role="button" class="btn btn-primary s_website_form_send">Submit</a>
                </div>
            </form>
        </section>
    `;

    await startInteractions(formTemplate);
    const checkboxEl = queryOne("input[type='checkbox']");

    expect(checkboxEl.getAttribute("aria-invalid")).toBeEmpty();
    expect(checkboxEl.getAttribute("aria-errormessage")).toBeEmpty();

    // Submit
    await click("a.s_website_form_send");
    expect(checkboxEl.getAttribute("aria-invalid")).toBe("true");
    const errorMessage = checkboxEl.getAttribute("aria-errormessage");
    expect(errorMessage).not.toBeEmpty();
    const errorMessageEl = queryOne(`#${errorMessage}`);
    expect(errorMessageEl).toHaveText("Please check this box if you want to proceed.");
    expect(errorMessageEl).toHaveClass("visually-hidden");

    // Fill mail
    await click("input[type='checkbox']");
    await advanceTime(400); // Debounce delay.

    // Submit
    await click("a.s_website_form_send");
    expect(checkboxEl.getAttribute("aria-invalid")).toBeEmpty();
    expect(checkboxEl.getAttribute("aria-errormessage")).toBeEmpty();
});

/**
 * "Checkbox 2" is required, and only visible while "Checkbox 1" is not
 * checked: the attributes the editor writes for that visibility rule.
 */
const formWithConditionalRequiredCheckbox = /* html */ `
    <section class="s_website_form">
        <form action="/website/form/" method="post" enctype="multipart/form-data" data-model_name="mail.mail">
            <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="boolean">
                <div class="row s_col_no_resize s_col_no_bgcolor">
                    <label class="col-sm-auto s_website_form_label" style="width: 200px;" for="checkbox1">
                        <span class="s_website_form_label_content">Checkbox 1</span>
                    </label>
                    <div class="col-sm">
                        <div class="form-check">
                            <input type="checkbox" value="Yes" class="s_website_form_input form-check-input" name="Checkbox 1" id="checkbox1">
                        </div>
                    </div>
                </div>
            </div>
            <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom s_website_form_required s_website_form_field_hidden_if d-none" data-type="boolean" data-visibility-dependency="Checkbox 1" data-visibility-comparator="!selected" data-visibility-condition="Yes">
                <div class="row s_col_no_resize s_col_no_bgcolor">
                    <label class="col-sm-auto s_website_form_label" style="width: 200px;" for="checkbox2">
                        <span class="s_website_form_label_content">Checkbox 2</span>
                        <span class="s_website_form_mark"> *</span>
                    </label>
                    <div class="col-sm">
                        <div class="form-check">
                            <input type="checkbox" value="Yes" class="s_website_form_input form-check-input" name="Checkbox 2" required="" id="checkbox2">
                        </div>
                    </div>
                </div>
            </div>
            <div class="mb-0 py-2 col-12 s_website_form_submit text-end s_website_form_no_submit_label" data-name="Submit Button">
                <div style="width: 200px;" class="s_website_form_label"></div>
                <span id="s_website_form_result"></span>
                <a href="#" role="button" class="btn btn-primary s_website_form_send">Submit</a>
            </div>
        </form>
    </section>
`;

test("visible conditional required checkbox blocks the form until checked", async () => {
    const formSent = Promise.withResolvers();
    onRpc("/website/form/mail.mail", () => {
        expect.step("form sent");
        formSent.resolve();
        return {};
    });
    await startInteractions(formWithConditionalRequiredCheckbox);
    const checkbox2El = queryOne("input[name='Checkbox 2']");
    checkField(checkbox2El, true, false);

    await click("a.s_website_form_send");
    checkField(checkbox2El, true, true);
    expect.verifySteps([]);

    await click(checkbox2El);
    await advanceTime(400); // Debounce delay.
    await click("a.s_website_form_send");
    await formSent.promise;
    expect.verifySteps(["form sent"]);
});

test("hidden conditional required checkbox does not block the form", async () => {
    const formSent = Promise.withResolvers();
    onRpc("/website/form/mail.mail", () => {
        expect.step("form sent");
        formSent.resolve();
        return {};
    });
    await startInteractions(formWithConditionalRequiredCheckbox);
    const checkbox2El = queryOne("input[name='Checkbox 2']");

    await click("input[name='Checkbox 1']");
    await advanceTime(400); // Debounce delay.
    // Hidden, hence disabled: no longer required.
    checkField(checkbox2El, false, false);

    await click("a.s_website_form_send");
    checkField(checkbox2El, false, false);
    await formSent.promise;
    expect.verifySteps(["form sent"]);
});

test("a custom field whose name has quotes is submitted under that name", async () => {
    // The form editor stores `Test1"'` as `Test1&quot;'`: the server decodes it.
    const fieldName = "Test1&quot;'";
    const formSent = Promise.withResolvers();
    onRpc("/website/form/mail.mail", async (request) => {
        const formData = await request.formData();
        expect(formData.get(fieldName)).toBe("test1");
        expect.step("form sent");
        formSent.resolve();
        return {};
    });
    await startInteractions(`
        <section class="s_website_form" data-snippet="s_website_form">
            <div class="container">
                <form action="/website/form/" method="post" enctype="multipart/form-data" class="o_mark_required" data-mark="*" data-model_name="mail.mail">
                    <div class="s_website_form_rows row s_col_no_bgcolor">
                        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="char">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="special">
                                    <span class="s_website_form_label_content">Test1"'</span>
                                </label>
                                <div class="col-sm">
                                    <input class="form-control s_website_form_input" type="text" name="${fieldName.replaceAll("&", "&amp;")}" id="special"/>
                                </div>
                            </div>
                        </div>
                        <div class="mb-0 py-2 col-12 s_website_form_submit" data-name="Submit Button">
                            <div style="width: 200px;" class="s_website_form_label"/>
                            <a href="#" role="button" class="btn btn-primary s_website_form_send">Submit</a>
                            <span id="s_website_form_result"/>
                        </div>
                    </div>
                </form>
            </div>
        </section>
    `);
    expect("input.s_website_form_input").toHaveAttribute("name", fieldName);
    // Blur rather than Enter, which would already submit the form.
    await contains("input.s_website_form_input").fill("test1", { confirm: "blur" });
    await advanceTime(400); // Debounce delay.
    await click("a.s_website_form_send");
    await formSent.promise;
    expect.verifySteps(["form sent"]);
});

function contactUsForm(emailTo = "") {
    return `
        <span class="hidden" data-for="contactus_form" data-values="{'email_to': 'company@mail.com'}"></span>
        <section class="s_website_form" data-snippet="s_website_form">
            <div class="container">
                <form id="contactus_form" action="/website/form/" method="post" enctype="multipart/form-data" class="o_mark_required" data-mark="*" data-model_name="mail.mail">
                    <div class="s_website_form_rows row s_col_no_bgcolor">
                        <div class="mb-3 col-12 s_website_form_field s_website_form_dnone">
                            <div class="row s_col_no_resize s_col_no_bgcolor">
                                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="contact7">
                                    <span class="s_website_form_label_content">Email To</span>
                                </label>
                                <div class="col-sm">
                                    <input id="contact7" type="hidden" class="form-control s_website_form_input" name="email_to"${emailTo ? ` value="${emailTo}"` : ""}/>
                                </div>
                            </div>
                        </div>
                        <div class="mb-0 py-2 col-12 s_website_form_submit" data-name="Submit Button">
                            <div style="width: 200px;" class="s_website_form_label"/>
                            <a href="#" role="button" class="btn btn-primary s_website_form_send">Submit</a>
                            <span id="s_website_form_result"/>
                        </div>
                    </div>
                </form>
            </div>
        </section>
    `;
}

async function expectContactUsSentTo(html, expectedEmailTo) {
    const formSent = Promise.withResolvers();
    onRpc("/website/form/mail.mail", async (request) => {
        const formData = await request.formData();
        expect.step(`sent to ${formData.get("email_to")}`);
        formSent.resolve();
        return {};
    });
    await startInteractions(html);
    await click("a.s_website_form_send");
    await formSent.promise;
    expect.verifySteps([`sent to ${expectedEmailTo}`]);
}

test("contact us form without recipient is sent to the email given by the server", async () => {
    await expectContactUsSentTo(contactUsForm(), "company@mail.com");
});

test("contact us form with an edited recipient is sent to that recipient", async () => {
    await expectContactUsSentTo(contactUsForm("test@test.test"), "test@test.test");
});

test("the server recipient email is not left in the form when interactions stop", async () => {
    // Interactions stop when the editor starts: the company email must not
    // become the saved recipient.
    const { core } = await startInteractions(contactUsForm());
    expect("input[name='email_to']").toHaveAttribute("value", "company@mail.com");
    core.stopInteractions();
    expect("input[name='email_to']").not.toHaveAttribute("value", "company@mail.com");
});

// Checks moved from website_form_editor_tour (the form built in the editor).
function charField(name, { classes = "", attrs = "", inputAttrs = "", type = "char" } = {}) {
    return `
        <div data-name="Field" class="s_website_form_field mb-3 col-12 ${classes}" data-type="${type}" ${attrs}>
            <div class="row s_col_no_resize s_col_no_bgcolor">
                <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="${name}">
                    <span class="s_website_form_label_content">${name}</span>
                </label>
                <div class="col-sm ${type === "date" ? "s_website_form_date" : ""}">
                    <input class="form-control s_website_form_input" type="text" name="${name}" id="${name}" ${inputAttrs}/>
                </div>
            </div>
        </div>`;
}

function choiceField(name, type, values, { classes = "", required = false, fieldType } = {}) {
    fieldType ??= type === "checkbox" ? "one2many" : "selection";
    const inputs = values
        .map(
            ([value, label], i) => `
                <div class="${type} col-12 col-lg-4 col-md-6">
                    <div class="form-check">
                        <input type="${type}" class="s_website_form_input form-check-input" id="${name}${i}" name="${name}" value="${value}" ${required ? "required" : ""}/>
                        <label class="form-check-label s_website_form_check_label" for="${name}${i}">${label}</label>
                    </div>
                </div>`
        )
        .join("");
    return `
        <div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom ${classes}" data-type="${fieldType}">
            <div class="row s_col_no_resize s_col_no_bgcolor">
                <label class="col-sm-auto s_website_form_label" style="width: 200px">
                    <span class="s_website_form_label_content">${name}</span>
                </label>
                <div class="col-sm">
                    <div class="row s_col_no_resize s_col_no_bgcolor s_website_form_multiple" data-name="${name}" data-display="horizontal">
                        ${inputs}
                    </div>
                </div>
            </div>
        </div>`;
}

function editorForm(fieldsXml) {
    return `
        <section class="s_website_form" data-snippet="s_website_form">
            <div class="container">
                <form action="/website/form/" method="post" enctype="multipart/form-data" class="o_mark_required" data-mark="*" data-model_name="mail.mail">
                    <div class="s_website_form_rows row s_col_no_bgcolor">
                        ${fieldsXml}
                        <div class="mb-0 py-2 col-12 s_website_form_submit" data-name="Submit Button">
                            <div style="width: 200px;" class="s_website_form_label"/>
                            <a href="#" role="button" class="btn btn-primary s_website_form_send">Submit</a>
                            <span id="s_website_form_result"/>
                        </div>
                    </div>
                </form>
            </div>
        </section>`;
}

test("'Is not equal to' rule on a record field hides the field when the record is checked", async () => {
    // Partners as checkboxes: their values are the record ids.
    await startInteractions(
        editorForm(
            choiceField(
                "recipient_ids",
                "checkbox",
                [
                    ["3", "Mitchell Admin"],
                    ["7", "Marc Demo"],
                ],
                { fieldType: "many2many" }
            ) +
                charField("Products", {
                    classes: "s_website_form_custom s_website_form_field_hidden_if d-none",
                    attrs: `data-visibility-dependency="recipient_ids" data-visibility-comparator="!selected" data-visibility-condition="3"`,
                })
        )
    );
    const productsEl = queryOne("input[name='Products']");
    checkField(productsEl, true, false);

    await click("input[name='recipient_ids'][value='3']");
    await advanceTime(400); // Debounce delay.
    checkField(productsEl, false, false);

    await click("input[name='recipient_ids'][value='3']");
    await advanceTime(400); // Debounce delay.
    checkField(productsEl, true, false);
});

test("hidden fields: model-required ones stay enabled, required ones are disabled", async () => {
    const visibleIfSet = `data-visibility-dependency="Philippe of Belgium" data-visibility-comparator="set"`;
    await startInteractions(
        editorForm(
            charField("Philippe of Belgium", { classes: "s_website_form_custom" }) +
                charField("subject", {
                    classes: "s_website_form_model_required s_website_form_field_hidden_if d-none",
                    attrs: visibleIfSet,
                    inputAttrs: `required="" value="Default Subject"`,
                }) +
                charField("body_html", {
                    classes: "s_website_form_required s_website_form_field_hidden_if d-none",
                    attrs: visibleIfSet,
                    inputAttrs: `required=""`,
                })
        )
    );
    const subjectEl = queryOne("input[name='subject']");
    const messageEl = queryOne("input[name='body_html']");
    expect(subjectEl).not.toBeVisible();
    expect(subjectEl).toBeEnabled();
    expect(subjectEl).toHaveValue("Default Subject");
    expect(messageEl).not.toBeVisible();
    expect(messageEl).not.toBeEnabled();

    await contains("input[name='Philippe of Belgium']").fill("x", { confirm: "blur" });
    await advanceTime(400); // Debounce delay.
    expect(subjectEl).toBeVisible();
    expect(messageEl).toBeVisible();
    expect(messageEl).toBeEnabled();
});

test("a default value stays the value attribute while the user's data is shown", async () => {
    const { core } = await startInteractions(
        editorForm(
            charField("name", {
                classes: "s_website_form_model_required",
                inputAttrs: `value="John Smith" data-fill-with="name"`,
            })
        )
    );
    const nameEl = queryOne("input[name='name']");
    expect(nameEl).toHaveValue("Mitchell Admin");
    expect(nameEl).toHaveAttribute("value", "John Smith");
    // Interactions stop when the editor starts: the default value is saved.
    core.stopInteractions();
    expect(nameEl).toHaveAttribute("value", "John Smith");
});

test("'Is after' rule on a date field", async () => {
    // 03/28/2017, as stored by the editor.
    const after20170328 = `data-visibility-dependency="field E" data-visibility-comparator="after" data-visibility-condition="1490659200"`;
    await startInteractions(
        editorForm(
            charField("field D", {
                classes: "s_website_form_custom s_website_form_field_hidden_if d-none",
                attrs: after20170328,
            }) +
                charField("field E", { classes: "s_website_form_custom", type: "date" })
        )
    );
    const fieldD = ".s_website_form_field:has(input[name='field D'])";
    expect(fieldD).not.toBeVisible();

    await contains("input[name='field E']").edit("25071981", { confirm: "blur" });
    await advanceTime(400); // Debounce delay.
    expect(fieldD).not.toBeVisible();

    await contains("input[name='field E']").edit("07/25/1981", { confirm: "blur" });
    await advanceTime(400); // Debounce delay.
    expect(fieldD).not.toBeVisible();

    await contains("input[name='field E']").edit("01/15/2020", { confirm: "blur" });
    await advanceTime(400); // Debounce delay.
    expect(fieldD).toBeVisible();
});

test("submitted data holds the checked, selected and typed values", async () => {
    const formSent = Promise.withResolvers();
    onRpc("/website/form/mail.mail", async (request) => {
        const formData = await request.formData();
        expect.step({
            Products: formData.get("Products"),
            Service: formData.get("Service"),
            State: formData.get("State"),
            body_html: formData.get("body_html"),
        });
        formSent.resolve();
        return {};
    });
    await startInteractions(
        editorForm(
            choiceField("Products", "checkbox", [
                ["Iphone", "Iphone"],
                ["Xperia", "Xperia"],
                ["Wiko Stairway", "Wiko Stairway"],
            ]) +
                choiceField("Service", "radio", [
                    ["After-sales Service", "After-sales Service"],
                    ["Development Service", "Development Service"],
                ]) +
                `<div data-name="Field" class="s_website_form_field mb-3 col-12 s_website_form_custom" data-type="many2one">
                    <div class="row s_col_no_resize s_col_no_bgcolor">
                        <label class="col-form-label col-sm-auto s_website_form_label" style="width: 200px" for="state">
                            <span class="s_website_form_label_content">State</span>
                        </label>
                        <div class="col-sm">
                            <select class="form-select s_website_form_input" name="State" id="state">
                                <option value="Belgium">Belgium</option>
                                <option value="44 - UK">44 - UK</option>
                            </select>
                        </div>
                    </div>
                </div>` +
                charField("body_html", { classes: "s_website_form_custom" })
        )
    );
    await click("input[name='Products'][value='Wiko Stairway']");
    await click("input[name='Products'][value='Xperia']");
    await click("input[name='Service'][value='Development Service']");
    await click("select[name='State']");
    await select("44 - UK");
    await contains("input[name='body_html']").fill("A useless message", { confirm: "blur" });
    await advanceTime(400); // Debounce delay.
    await click("a.s_website_form_send");
    await formSent.promise;
    expect.verifySteps([
        {
            Products: "Xperia,Wiko Stairway",
            Service: "Development Service",
            State: "44 - UK",
            body_html: "A useless message",
        },
    ]);
});
