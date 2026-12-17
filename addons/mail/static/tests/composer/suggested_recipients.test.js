import {
    click,
    contains as mailContains,
    defineMailModels,
    hover,
    insertText,
    onRpcBefore,
    openFormView,
    registerArchs,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { insertTextInComposer } from "@mail/../tests/mail_test_helpers_composer";
import { advanceTime, describe, expect, test, waitFor, waitForNone } from "@odoo/hoot";
import { tick } from "@odoo/hoot-mock";
import { contains, mockService, onRpc } from "@web/../tests/web_test_helpers";
import { OPEN_DELAY } from "@web/core/tooltip/tooltip_plugin";

describe.current.tags("desktop");
defineMailModels();

const archs = {
    "res.fake,false,form": `
        <form string="Fake">
            <sheet></sheet>
            <chatter/>
        </form>`,
    "res.partner,false,form": `
        <form string="Partner">
            <sheet>
                <field name="name"/>
                <field name="email"/>
                <field name="phone"/>
            </sheet>
        </form>`,
};

test("Show 'Followers only' placeholder for recipients input when no recipient", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({ name: "test name 1", email: "test1@odoo.com" });
    await start();
    await openFormView("res.partner", partnerId);
    await click("button:text('Send message')");
    await waitFor(
        ".o-mail-RecipientsInput .o-autocomplete--input[placeholder='Followers only']:count(1)"
    );
});

test("Opening full composer in 'send message' mode should copy selected suggested recipients", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "John Jane",
        email: "john@jane.be",
    });
    const fakeId = pyEnv["res.fake"].create({
        email_cc: "john@test.be",
        phone: "123456789",
        partner_ids: [partnerId],
    });
    const { promise: doActionCalled, resolve: resolveDoActionCalled } = Promise.withResolvers();
    mockService("action", {
        async doAction(action) {
            if (action?.res_model === "res.fake") {
                return super.doAction(...arguments);
            }
            expect.step("do-action");
            expect(action.name).toBe("Compose Email");
            expect(action.context.default_subtype_xmlid).toBe("mail.mt_comment");
            expect(action.context.default_partner_ids).toHaveLength(2);
            const [johnTestPartnerId] = pyEnv["res.partner"].search([
                ["email", "=", "john@test.be"],
            ]);
            expect(action.context.default_partner_ids).toEqual([johnTestPartnerId, partnerId]);
            resolveDoActionCalled();
        },
    });
    await start();
    await openFormView("res.fake", fakeId);
    await click("button:text('Send message')");
    await waitFor(".o-mail-RecipientsInput .o_tag_badge_text:contains(John Jane):count(1)");
    await waitFor(".o-mail-RecipientsInput .o_tag_badge_text:contains(john@test.be):count(1)");
    await click("button[title='Open Full Composer']");
    await doActionCalled;
    await expect.waitForSteps(["do-action"]);
});

test("Opening full composer in 'log note' mode should not copy selected suggested recipients", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "John Jane",
        email: "john@jane.be",
    });
    const fakeId = pyEnv["res.fake"].create({
        email_cc: "john@test.be",
        partner_ids: [partnerId],
    });
    const { promise: doActionCalled, resolve: resolveDoActionCalled } = Promise.withResolvers();
    mockService("action", {
        async doAction(action) {
            if (action?.res_model === "res.fake") {
                return super.doAction(...arguments);
            }
            expect.step("do-action");
            expect(action.name).toBe("Log note");
            expect(action.context.default_subtype_xmlid).toBe("mail.mt_note");
            expect(action.context.default_partner_ids).toBeEmpty();
            resolveDoActionCalled();
        },
    });
    await start();
    await openFormView("res.fake", fakeId);
    await click("button:text('Send message')");
    await waitFor(".o-mail-RecipientsInput .o_tag_badge_text:contains(John Jane):count(1)");
    await waitFor(".o-mail-RecipientsInput .o_tag_badge_text:contains(john@test.be):count(1)");
    await click("button:text('Log note')");
    await waitFor(".o-mail-Composer [o-we-hint-text='Log an internal note…']:count(1)");
    await click("button[title='Open Full Composer']");
    await doActionCalled;
    await expect.waitForSteps(["do-action"]);
});

test("Check that a partner is created for new followers when sending a message", async () => {
    const pyEnv = await startServer();
    const [partnerId, partnerId_2] = pyEnv["res.partner"].create([
        { name: "John Jane", email: "john@jane.be" },
        { name: "Peter Johnson", email: "peter@johnson.be" },
    ]);
    const fakeId = pyEnv["res.fake"].create({
        email_cc: "john@test.be",
        partner_ids: [partnerId],
    });
    pyEnv["mail.followers"].create({
        partner_id: partnerId_2,
        email: "peter@johnson.be",
        is_active: true,
        res_id: fakeId,
        res_model: "res.fake",
    });
    registerArchs(archs);
    await start();
    await openFormView("res.fake", fakeId);
    await waitFor(".o-mail-Followers-counter:text('1'):count(1)");
    await contains("button:text('Send message'):enabled:count(1)").click();
    await waitFor(".o-mail-RecipientsInput .o_tag_badge_text:contains(John Jane):count(1)");
    await waitFor(".o-mail-RecipientsInput .o_tag_badge_text:contains(john@test.be):count(1)");
    // Ensure that partner `john@test.be` is created while sending the message (not before)
    const partners = pyEnv["res.partner"].search_read([["email", "=", "john@test.be"]]);
    expect(partners).toHaveLength(0);
    await insertTextInComposer(".o-mail-Composer", "Dummy Message");
    await contains(".o-mail-Composer-send:enabled:count(1)").click();
    await waitFor(".o-mail-Followers-counter:text('1'):count(1)");
});

test("suggest recipient on 'Send message' composer", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "Peter Johnson",
        email: "peter@johnson.be",
    });
    const fakeId = pyEnv["res.fake"].create({ email_cc: "john@test.be" });
    pyEnv["mail.followers"].create({
        partner_id: partnerId,
        email: "peter@johnson.be",
        is_active: true,
        res_id: fakeId,
        res_model: "res.fake",
    });
    registerArchs(archs);
    await start();
    await openFormView("res.fake", fakeId);
    await waitFor(".o-mail-Followers-counter:text('1'):count(1)");
    await contains("button:text('Send message'):enabled:count(1)").click();
    await waitFor(".o-mail-RecipientsInput .o_tag_badge_text:contains(john@test.be):count(1)");
    // Ensure that partner `john@test.be` is created before sending the message
    expect(pyEnv["res.partner"].search_read([["email", "=", "john@test.be"]])).toHaveLength(0);
    await insertTextInComposer(".o-mail-Composer", "Dummy Message");
    await contains(".o-mail-Composer-send:enabled:count(1)").click();
    await tick();
    expect(pyEnv["res.partner"].search_read([["email", "=", "john@test.be"]])).toHaveLength(1);
    await waitFor(".o-mail-Followers-counter:text('1'):count(1)");
});

test("suggested recipients should not be notified when posting an internal note", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "John Jane",
        email: "john@jane.be",
    });
    const fakeId = pyEnv["res.fake"].create({ partner_ids: [partnerId] });
    onRpcBefore("/mail/message/post", (args) => {
        expect.step("message_post");
        expect(args.post_data.partner_ids).toBeEmpty();
    });
    await start();
    await openFormView("res.fake", fakeId);
    await click("button:text('Log note')");
    await insertTextInComposer(".o-mail-Composer", "Dummy Message");
    await click(".o-mail-Composer-send:enabled");
    await waitFor(".o-mail-Message:count(1)");
    await expect.waitForSteps(["message_post"]);
});

test("suggested recipients are posted as the partner they stand for", async () => {
    const pyEnv = await startServer();
    const [, partnerId] = pyEnv["res.partner"].create([
        { name: "Jane Office", email: "jane@example.com" },
        { name: "Jane Home", email: "jane@example.com" },
    ]);
    const fakeId = pyEnv["res.fake"].create({ partner_ids: [partnerId] });
    onRpcBefore("/mail/message/post", (args) => {
        expect.step("message_post");
        expect(args.post_data.partner_ids).toEqual([partnerId]);
        expect(args.post_data.partner_emails).toBe(undefined);
    });
    registerArchs(archs);
    await start();
    await openFormView("res.fake", fakeId);
    await click("button", { text: "Send message" });
    await waitFor(".o-mail-RecipientsInput .o_tag_badge_text:contains(Jane Home)");
    await insertTextInComposer(".o-mail-Composer", "Dummy Message");
    await click(".o-mail-Composer-send:enabled");
    await expect.waitForSteps(["message_post"]);
});

test("suggested recipients without name should show display_name instead", async () => {
    const pyEnv = await startServer();
    const [partner1, partner2] = pyEnv["res.partner"].create([
        { name: "Test Partner" },
        // Partner without name
        { type: "invoice" },
    ]);

    pyEnv["res.partner"].write([partner2], { parent_id: partner1 });
    const fakeId = pyEnv["res.fake"].create({ partner_ids: [partner2] });
    registerArchs(archs);
    await start();
    await openFormView("res.fake", fakeId);
    await click("button", { text: "Send message" });
    await mailContains(".o-mail-RecipientsInput .o_tag_badge_text", {
        text: "Test Partner, Invoice",
    });
});

test("update email for the partner on the fly", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "John Jane",
    });
    const fakeId = pyEnv["res.fake"].create({ partner_ids: [partnerId] });
    registerArchs(archs);
    await start();
    await openFormView("res.fake", fakeId);
    await click("button:text('Send message')");
    await insertText(".o-mail-RecipientsInputTagsListPopover input", "john@jane.be");
    await click(".o-mail-RecipientsInputTagsListPopover .btn-primary");

    await insertTextInComposer(".o-mail-Composer", "Dummy Message");
    await click(".o-mail-Composer-send:enabled");
    await waitFor(".o-mail-Message:count(1)");
    await waitFor(".o-mail-Followers-counter:text('0'):count(1)");
});

test("recipients dropdown only offers 'Create' when the input has text", async () => {
    const pyEnv = await startServer();
    const fakeId = pyEnv["res.fake"].create({});
    registerArchs(archs);
    await start();
    await openFormView("res.fake", fakeId);
    await click("button", { text: "Send message" });
    await insertText(".o-mail-RecipientsInput .o-autocomplete--input", "New");
    await advanceTime(250); // AutoComplete input debounce
    await mailContains(".o_m2o_dropdown_option_create", { text: "Create New" });
    await insertText(".o-mail-RecipientsInput .o-autocomplete--input", "", { replace: true });
    await advanceTime(250); // AutoComplete input debounce
    await waitForNone(".o_m2o_dropdown_option_create");
});

test("suggested recipients should not be added as follower when posting a message", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "John Jane",
        email: "john@jane.be",
    });
    const fakeId = pyEnv["res.fake"].create({ partner_ids: [partnerId] });
    registerArchs(archs);
    await start();
    await openFormView("res.fake", fakeId);
    await waitFor(".o-mail-Followers-counter:text('0'):count(1)");
    await contains("button:text('Send message'):enabled:count(1)").click();
    await insertTextInComposer(".o-mail-Composer", "Dummy Message");
    await contains(".o-mail-Composer-send:enabled:count(1)").click();
    await waitFor(".o-mail-Message:count(1)");
    await waitFor(".o-mail-Followers-counter:text('0'):count(1)");
});

test("closing full composer in 'log note' mode should preserve suggested recipients", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "John Jane",
        email: "john@jane.be",
    });
    const fakeId = pyEnv["res.fake"].create({
        email_cc: "john@test.be",
        partner_ids: [partnerId],
    });
    registerArchs(archs);
    await start();
    await openFormView("res.fake", fakeId);
    await click("button:text('Log note')");
    await click("button[title='Open Full Composer']");
    await waitFor(".o_dialog .o_form_view:count(1)");
    // close the full composer dialog
    await click(".o_dialog header .btn-close");
    await waitForNone(".o_dialog");
    // suggested recipients should still be present when clicking on send message
    await click("button:text('Send message')");
    await waitFor(".o-mail-RecipientsInput .o_tag_badge_text:contains(John Jane):count(1)");
    await waitFor(".o-mail-RecipientsInput .o_tag_badge_text:contains(john@test.be):count(1)");
});

test("Hovering a recipient tag opens its avatar card", async () => {
    const pyEnv = await startServer();
    const partnerId = pyEnv["res.partner"].create({
        name: "John Jane",
        email: "john@jane.be",
        phone: "+32 470 00 00 00",
    });
    const fakeId = pyEnv["res.fake"].create({ partner_ids: [partnerId] });
    registerArchs(archs);
    const { promise: readHeld, resolve: releaseRead } = Promise.withResolvers();
    onRpc("res.partner", "read", async () => {
        await readHeld;
    });
    await start();
    await openFormView("res.fake", fakeId);
    await click("button:text('Send message')");
    await hover(".o-mail-RecipientsInput .o_tag:contains(John Jane)");
    await advanceTime(OPEN_DELAY);
    // The card does not wait for the partner read: only the phone does.
    await waitFor(".o_avatar_card:contains(John Jane):contains(john@jane.be):count(1)");
    await waitForNone(".o-mail-avatar-card-tel");
    releaseRead();
    await waitFor(".o-mail-avatar-card-tel:contains(+32 470 00 00 00)");
    await hover(".o-mail-Composer-html");
    await advanceTime(100); // useHover away delay
    await waitForNone(".o_avatar_card");
});
