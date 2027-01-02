import { getContent, setSelection } from "@html_editor/../tests/_helpers/selection";
import { insertText, pasteHtml } from "@html_editor/../tests/_helpers/user_actions";
import { FileSelector } from "@html_editor/main/media/media_dialog/file_selector";
import { uploadService } from "@html_editor/main/media/media_dialog/upload_progress_toast/upload_service";
import { HtmlComposerMessageField } from "@mail/views/web/fields/html_composer_message_field/html_composer_message_field";
import { beforeEach, describe, expect, test } from "@odoo/hoot";
import {
    manuallyDispatchProgrammaticEvent,
    press,
    queryAll,
    queryAllTexts,
    queryOne,
    setInputFiles,
    waitFor,
    waitForNone,
} from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import {
    contains,
    getService,
    makeMockServer,
    mockService,
    mountView,
    onRpc,
    serverState,
} from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import {
    click,
    contains as mailContains,
    defineMailModels,
    hover,
    mailModels,
    onRpcBefore,
    openFormView,
    openView,
    registerArchs,
    start,
    startServer,
} from "../mail_test_helpers";
import { htmlInsertText } from "../mail_test_helpers_html";

// Need this hack to use the arch in mountView(...)
mailModels.MailComposeMessage._views = {};

defineMailModels([]);

let htmlEditor;
beforeEach(() => {
    patch(HtmlComposerMessageField.prototype, {
        onEditorLoad(editor) {
            htmlEditor = editor;
            return super.onEditorLoad(...arguments);
        },
    });
});

test("media dialog: upload", async function () {
    const { promise: isUploaded, resolve: resolveUpload } = Promise.withResolvers();
    patch(FileSelector.prototype, {
        async onUploaded() {
            await super.onUploaded(...arguments);
            resolveUpload();
        },
    });

    mockService("upload", uploadService);

    const { env } = await makeMockServer();
    const resId = env["mail.compose.message"].create({
        display_name: "Some Composer",
        body: "Hello",
        attachment_ids: [],
    });

    let newAttachmentId;
    onRpc("web_save", ({ args }) => {
        expect.step("web_save");
        const createVals = args[1];
        expect(createVals.attachment_ids[0][0]).toBe(4); // link command
        expect(createVals.attachment_ids[0][1]).toBe(newAttachmentId); // on attachment id "5"
    });
    onRpc("/html_editor/attachment/add_data", () => {
        const attachment = {
            name: "test.jpg",
            description: false,
            mimetype: "image/jpeg",
            checksum: "7951a43bbfb08fd742224ada280913d1897b89ab",
            url: false,
            type: "binary",
            res_id: 0,
            res_model: "mail.compose.message",
            public: false,
            access_token: false,
            image_src: "/web/image/1-a0e63e61/test.jpg",
            image_width: 1,
            image_height: 1,
            original_id: false,
        };
        newAttachmentId = env["ir.attachment"].create(attachment);
        attachment.id = newAttachmentId;
        return attachment;
    });

    onRpc("ir.attachment", "generate_access_token", () => ["129a52e1-6bf2-470a-830e-8e368b022e13"]);
    await mountView({
        type: "form",
        resId,
        resModel: "mail.compose.message",
        arch: `
        <form>
            <field name="body" type="html" widget="html_composer_message"/>
            <field name="attachment_ids" widget="many2many_binary"/>
        </form>`,
    });

    const anchorNode = queryOne(".odoo-editor-editable div.o-paragraph");
    setSelection({ anchorNode, anchorOffset: 0 });

    // Open media dialog
    await animationFrame();
    await insertText(htmlEditor, "/image");
    await press("Enter");

    // upload test
    await mailContains(".modal-title", { text: "Select a media" });
    await waitForNone("[name='attachment_ids'] .o_attachment[title='test.jpg']");
    const fileInputs = queryAll(".o_select_media_dialog input.d-none.o_file_input");
    const fileB64 =
        "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD3+iiigD//2Q==";
    const fileBytes = new Uint8Array(
        atob(fileB64)
            .split("")
            .map((char) => char.charCodeAt(0))
    );
    // redefine 'files' so we can put mock data in through js
    fileInputs.forEach((input) =>
        Object.defineProperty(input, "files", {
            value: [new File(fileBytes, "test.jpg", { type: "image/jpeg" })],
        })
    );
    fileInputs.forEach((input) => {
        manuallyDispatchProgrammaticEvent(input, "change");
    });

    await isUploaded;
    await waitFor("[name='attachment_ids'] .o_attachment[title='test.jpg']:count(1)");

    await contains(".o_form_button_save").click();
    await expect.waitForSteps(["web_save"]);
});

test("mention a partner, from the suggestions or pasted", async () => {
    onRpc("res.partner", "get_mention_suggestions", ({ kwargs }) => {
        expect.step(`get_mention_suggestions: ${kwargs.search}`);
    });
    const pyEnv = await startServer();
    registerArchs({
        "mail.compose.message,false,form": `
        <form>
            <field name="body" type="html" widget="html_composer_message"/>
        </form>`,
    });
    const composerId = pyEnv["mail.compose.message"].create({
        subject: "Greetings",
        body: "<p><br></p>",
        model: "res.partner",
    });
    await start();
    await openView({
        res_model: "mail.compose.message",
        res_id: composerId,
        views: [["mail.compose.message,false,form", "form"]],
    });
    const editable = queryOne(`.odoo-editor-editable`);
    setSelection({ anchorNode: editable.firstChild, anchorOffset: 0 });
    await htmlInsertText(htmlEditor, "@");
    await expect.waitForSteps(["get_mention_suggestions: "]);
    await htmlInsertText(htmlEditor, "a");
    await expect.waitForSteps(["get_mention_suggestions: a"]);
    await waitFor(".overlay .o-mail-NavigableList .o-mail-NavigableList-item:count(1)");
    expect(queryAllTexts(".overlay .o-mail-NavigableList .o-mail-NavigableList-item")).toEqual([
        "Mitchell Admin",
    ]);

    await press("enter");
    await waitFor(
        ".odoo-editor-editable a.o_mail_redirect:has(img.o-mail-partnerMention-avatar):text('@Mitchell Admin'):count(1)"
    );
<<<<<<< 7447b47d6a8976d84037b00c268aa1acc1e9ce26
    const mentionEl = queryOne(".odoo-editor-editable a.o_mail_redirect");
    expect(mentionEl).toHaveAttribute("contenteditable", "false");
    expect(mentionEl).toHaveAttribute("data-oe-id", String(serverState.partnerId));
    expect(mentionEl).toHaveAttribute("data-oe-model", "res.partner");
    expect(mentionEl).toHaveAttribute("href", `/odoo/res.partner/${serverState.partnerId}`);
    expect(getContent(editable)).toMatch(/^<p>\uFEFF<a [^>]*>.*<\/a>\uFEFF&nbsp;\[\]<\/p>$/);
    const savedMentionEl = htmlEditor.getElContent().querySelector("a.o_mail_redirect");
    expect(savedMentionEl).toHaveAttribute("class", "o_mail_redirect");
    expect(savedMentionEl.innerHTML).toBe("@Mitchell Admin");
||||||| a06d662efa84484b34337b9811bde64b3faff775
=======
    pasteHtml(
        htmlEditor,
        `<a class="o_mail_redirect" style="font-size: 14px;" href="#pasted" data-oe-id="${serverState.partnerId}" data-oe-model="res.partner">@Mitchell Admin</a> <a class="btn btn-primary rounded-pill" href="https://www.odoo.com">Open</a>`
    );
    await waitFor(".odoo-editor-editable a.btn.btn-primary.rounded-pill:contains('Open')");
    expect(".odoo-editor-editable a[href='#pasted']").toHaveOuterHTML(
        `<a class="o_mail_redirect" href="#pasted" data-oe-id="${serverState.partnerId}" data-oe-model="res.partner" contenteditable="false">@Mitchell Admin</a>`
    );
>>>>>>> d03196b9d47634a251776bff1470555389c3a244
});

test("send the canned responses inserted", async () => {
    onRpc("mail.compose.message", "action_send_mail", ({ kwargs }) => {
        expect.step(`action_send_mail: ${kwargs.context.canned_response_ids}`);
        return { type: "ir.actions.act_window_close" };
    });
    mailModels.MailComposeMessage._views = {
        "form,false": `
        <form js_class="mail_composer_form">
            <field name="body" type="html" widget="html_composer_message"/>
            <footer>
                <button string="Log" name="action_send_mail" type="object" class="o_mail_send"/>
            </footer>
        </form>`,
    };
    const pyEnv = await startServer();
    const cannedResponseId = pyEnv["mail.canned.response"].create({
        source: "hello",
        substitution: "Hello, how may I help you?",
    });
    const composerId = pyEnv["mail.compose.message"].create({
        body: "<p><br></p>",
        model: "res.partner",
        res_ids: JSON.stringify([serverState.partnerId]),
    });
    await start();
    await getService("action").doAction({
        res_id: composerId,
        res_model: "mail.compose.message",
        target: "new",
        type: "ir.actions.act_window",
        views: [[false, "form"]],
    });
    await waitFor(".modal .odoo-editor-editable");
    const editable = queryOne(".modal .odoo-editor-editable");
    setSelection({ anchorNode: editable.firstChild, anchorOffset: 0 });
    await htmlInsertText(htmlEditor, "::");
    await click(".o-mail-NavigableList-item:text('hello Hello, how may I help you?')");
    await mailContains(".modal .odoo-editor-editable:contains('Hello, how may I help you?')");
    await click(".modal .o_mail_send");
    await expect.waitForSteps([`action_send_mail: ${cannedResponseId}`]);
});

describe("Remove attachments", () => {
    beforeEach(() => {
        mailModels.MailComposeMessage._views = {
            "form,false": `
            <form js_class="mail_composer_form">
                <field name="body" type="html" widget="html_composer_message"/>
                <field name="attachment_ids" widget="mail_composer_attachment_list"/>
            </form>`,
        };
    });

    test("should remove file from html editor if removed from attachment list", async () => {
        mockService("uploadLocalFiles", {
            async upload() {
                expect.step("File Uploaded");
                return [{ id: 1, name: "file.txt", public: true, checksum: "123" }];
            },
        });
        await start();
        await openFormView("res.partner", serverState.partnerId);
        await click("button:text('Log note')");
        await click("button[title='Open Full Composer']");
        await waitFor(".modal .odoo-editor-editable");
        const anchorNode = queryOne(".modal .odoo-editor-editable div.o-paragraph");
        setSelection({ anchorNode, anchorOffset: 0 });
        await insertText(htmlEditor, "/file");
        await press("Enter");
        await expect.waitForSteps(["File Uploaded"]);
        await waitFor("[name='attachment_ids'] a:contains('file.txt')");
        await waitFor(".modal .odoo-editor-editable .o_file_box:has(a:contains('file.txt'))");
        await click("[name='attachment_ids'] button:has(i[data-icon='close'])");
        await waitForNone("[name='attachment_ids'] a:contains('file.txt')");
        await waitForNone(".modal .odoo-editor-editable .o_file_box:has(a:contains('file.txt'))");
    });

    test("should remove image from html editor if removed from attachment list", async () => {
        patch(FileSelector.prototype, {
            async onUploaded() {
                await super.onUploaded(...arguments);
                expect.step("Image Uploaded");
            },
        });
        onRpc("/html_editor/attachment/add_data", () => ({
            id: 1,
            name: "test.jpg",
            description: false,
            mimetype: "image/jpeg",
            checksum: "7951a43bbfb08fd742224ada280913d1897b89ab",
            url: false,
            type: "binary",
            res_id: 0,
            res_model: "mail.compose.message",
            public: false,
            access_token: false,
            image_src: "/web/image/1-a0e63e61/test.jpg",
            image_width: 1,
            image_height: 1,
            original_id: false,
        }));
        onRpc("ir.attachment", "generate_access_token", () => [
            "129a52e1-6bf2-470a-830e-8e368b022e13",
        ]);

        await start();
        await openFormView("res.partner", serverState.partnerId);
        await click("button:text('Log note')");
        await click("button[title='Open Full Composer']");
        await waitFor(".modal .odoo-editor-editable");
        const anchorNode = queryOne(".modal .odoo-editor-editable div.o-paragraph");
        setSelection({ anchorNode, anchorOffset: 0 });
        await insertText(htmlEditor, "/image");
        await press("Enter");
        await animationFrame();
        const fileInput = queryOne(".o_select_media_dialog input.d-none.o_file_input");
        Object.defineProperty(fileInput, "files", {
            value: [new File([], "test.jpg", { type: "image/jpeg" })],
        });
        manuallyDispatchProgrammaticEvent(fileInput, "change");
        await expect.waitForSteps(["Image Uploaded"]);
        await waitFor("[name='attachment_ids'] a:contains('test.jpg')");
        await waitFor(".modal .odoo-editor-editable img[data-attachment-id='1']");
        await click("[name='attachment_ids'] button:has(i[data-icon='close'])");
        await waitForNone("[name='attachment_ids'] a:contains('test.jpg')");
        await waitForNone(".modal .odoo-editor-editable img[data-attachment-id='1']");
    });
});

test("wait for attachments to be uploaded before sending message", async function () {
    const uploadRelease = Promise.withResolvers();
    const mailSent = Promise.withResolvers();
    onRpcBefore("/mail/attachment/upload", async () => {
        expect.step("upload");
        await uploadRelease.promise;
    });
    onRpc("mail.compose.message", "web_save", ({ args }) => {
        expect.step("web_save");
        expect(args[1].attachment_ids).toHaveLength(1);
    });
    onRpc("action_send_mail", () => {
        expect.step("action_send_mail");
        mailSent.resolve();
        return { type: "ir.actions.act_window_close" };
    });

    const pyEnv = await startServer();
    const resId = pyEnv["mail.compose.message"].create({
        display_name: "Some Composer",
        body: "Hello World!",
        attachment_ids: [],
        model: "res.partner",
        res_ids: JSON.stringify([serverState.partnerId]),
    });
    const arch = `
        <form>
            <field name="model" invisible="1"/>
            <field name="res_ids" invisible="1"/>
            <field name="body" type="html"/>
            <button string="Send" name="action_send_mail" type="object" class="o_mail_send"/>
            <field name="attachment_ids" widget="mail_composer_attachment_selector"/>
        </form>
    `;
    await start();
    await openFormView("mail.compose.message", resId, { arch });

    const file = new File(["test"], "fake_file.txt", { type: "text/plain" });
    await click(".o_field_mail_composer_attachment_selector button");
    await setInputFiles([file]);
    await expect.waitForSteps(["upload"]);

    await click(".o_mail_send");
    await animationFrame();
    expect.verifySteps([]);

    uploadRelease.resolve();
    await mailSent.promise;
    expect.verifySteps(["web_save", "action_send_mail"]);
});

describe("Full composer focus", () => {
    beforeEach(() => {
        mailModels.MailComposeMessage._views = {
            "form,false": `
            <form js_class="mail_composer_form" disable_autofocus="1">
                <field name="composition_comment_option" invisible="1"/>
                <field name="partner_ids" widget="many2many_tags_email"
                    context="{'forward_mode': composition_comment_option == 'forward'}"/>
                <field name="body" type="html" widget="html_composer_message"/>
            </form>`,
        };
    });

    test("should focus the body when expanding the chatter composer", async () => {
        await start();
        await openFormView("res.partner", serverState.partnerId);
        await click("button", { text: "Send message" });
        await click("button[title='Open Full Composer']");
        await waitFor("[name='body'] .odoo-editor-editable");
        expect("[name='body'] .odoo-editor-editable").toBeFocused();
    });

    test.tags("desktop");
    test("should focus the recipients when forwarding a message", async () => {
        const pyEnv = await startServer();
        pyEnv["mail.message"].create({
            body: "Forward me",
            message_type: "comment",
            model: "res.partner",
            res_id: serverState.partnerId,
        });
        await start();
        await openFormView("res.partner", serverState.partnerId);
        await hover(".o-mail-Message");
        await click(".o-mail-Message [title='Expand']");
        await click(".o-dropdown-item:contains('Forward')");
        await waitFor("[name='body'] .odoo-editor-editable");
        expect("[name='partner_ids'] input").toBeFocused();
    });
});
