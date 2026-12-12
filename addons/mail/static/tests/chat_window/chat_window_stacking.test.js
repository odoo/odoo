import {
    click,
    defineMailModels,
    expectShownAbove,
    setupChatHub,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, getFixture, test, waitFor, waitForNone } from "@odoo/hoot";
import { getService } from "@web/../tests/web_test_helpers";

import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

describe.current.tags("desktop");
defineMailModels();

test("chat window opened by the user over a dialog shows above it, below later overlays", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    getService("dialog").add(ConfirmationDialog, { body: "Wizard", confirm: () => {} });
    await waitFor(".o_dialog:contains(Wizard)");
    const channel = await getService("mail.store")["discuss.channel"].getOrFetch(channelId);
    await channel.openChatWindow({ focus: true });
    await expectShownAbove(".o-mail-ChatWindow", ".o_dialog:contains(Wizard) .modal");

    getService("dialog").add(ConfirmationDialog, { body: "Later", confirm: () => {} });
    await expectShownAbove(".o_dialog:contains(Later) .modal", ".o-mail-ChatWindow");
});

test("chat window opened in the background stays below the open dialogs", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    getService("dialog").add(ConfirmationDialog, { body: "Wizard", confirm: () => {} });
    await waitFor(".o_dialog:contains(Wizard)");
    const channel = await getService("mail.store")["discuss.channel"].getOrFetch(channelId);
    await channel.openChatWindow({ focus: false });
    await expectShownAbove(".o_dialog:contains(Wizard) .modal", ".o-mail-ChatWindow");
});

test("chat window returns below the overlays once the dialog it was opened over is closed", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    getService("dialog").add(ConfirmationDialog, { body: "Wizard", confirm: () => {} });
    await waitFor(".o_dialog:contains(Wizard)");
    const channel = await getService("mail.store")["discuss.channel"].getOrFetch(channelId);
    await channel.openChatWindow({ focus: true });
    await waitFor(".o-mail-ChatWindow[style*='z-index']");
    await click(".o_dialog:contains(Wizard) .btn-primary");
    await waitForNone(".o_dialog");
    await waitFor(".o-mail-ChatWindow:not([style*='z-index'])");
});

test("file viewer opened from a chat window shows above it", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.png",
        mimetype: "image/png",
        res_id: channelId,
        res_model: "discuss.channel",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    setupChatHub({ opened: [channelId] });
    await start();
    await click(".o-mail-ChatWindow .o-mail-AttachmentImage");
    await expectShownAbove(".o-FileViewer", ".o-mail-ChatWindow");
});

test("folding a chat window shown above a dialog keeps its bubble above the dialog", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    await start();
    getService("dialog").add(ConfirmationDialog, { body: "Wizard", confirm: () => {} });
    await waitFor(".o_dialog:contains(Wizard)");
    const channel = await getService("mail.store")["discuss.channel"].getOrFetch(channelId);
    await channel.openChatWindow({ focus: true });
    await click(".o-mail-ChatWindow-header [title='Fold']");
    await waitFor(".o-mail-ChatBubble[name='General']");
    await expectShownAbove(".o-mail-ChatHub-bubbles", ".o_dialog:contains(Wizard) .modal");
});

test("chat window stays below the fullscreen layers of the page", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    setupChatHub({ opened: [channelId] });
    await start();
    // a fullscreen editor of the page, such as the mass mailing one
    const fullscreen = document.createElement("div");
    fullscreen.className = "o-test-fullscreen position-fixed top-0 start-0 w-100 h-100 bg-view";
    fullscreen.style.zIndex =
        "calc((var(--o-bs-zindex-fixed) + var(--o-bs-zindex-modal-backdrop)) / 2)";
    getFixture().append(fullscreen);
    await expectShownAbove(".o-test-fullscreen", ".o-mail-ChatWindow");
});
