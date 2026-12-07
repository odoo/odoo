import {
    click,
    defineMailModels,
    inputFiles,
    onRpcBefore,
    openDiscuss,
    openFormView,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { describe, expect, test, waitFor, waitForNone } from "@odoo/hoot";
import { mockFetch, mockUserAgent } from "@odoo/hoot-mock";
import { contains, makeServerError, onRpc, serverState } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";

import { downloadFile } from "@web/core/network/download";
import { getOrigin } from "@web/core/utils/urls";
import { isMobileOS } from "@web/core/browser/feature_detection";

describe.current.tags("desktop");
defineMailModels();

test("simplest layout", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.txt",
        mimetype: "text/plain",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-Message .o-mail-AttachmentList:count(1)");
    expect(".o-mail-AttachmentContainer:first").toHaveAttribute("title", "test.txt");
    await waitFor(".o-mail-AttachmentCard-image:count(1)");
    expect(".o-mail-AttachmentCard-image:first").toHaveClass("o_image"); // required for mimetype.scss style
    expect(".o-mail-AttachmentCard-image:first").toHaveAttribute("data-mimetype", "text/plain"); // required for mimetype.scss style
    await waitFor(".o-mail-AttachmentButtons button:count(2)");
    await waitFor(".o-mail-Attachment-unlink:count(1)");
    await waitFor(".o-mail-AttachmentButtons button[title='Download']:count(1)");
});

test("layout with card details and filename and extension", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.txt",
        mimetype: "text/plain",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentCard-info:text('test.txt'):count(1)");
});

test("link-type attachment should have open button instead of download button", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachment_ids = pyEnv["ir.attachment"].create([
        {
            name: "url.example",
            mimetype: "text/plain",
            type: "url",
            url: "https://www.odoo.com",
        },
        {
            name: "test.txt",
            mimetype: "text/plain",
        },
    ]);
    pyEnv["mail.message"].create({
        attachment_ids,
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentCard:count(2)");
    await waitFor(".o-mail-AttachmentCard:eq(0):text('url.example'):count(1)");
    await waitFor(".o-mail-AttachmentCard:eq(1):text('test.txt'):count(1)");
    await waitFor(
        ".o-mail-AttachmentContainer:eq(0) .o-mail-AttachmentButtons a[title='Open Link']:count(1)"
    );
    await waitForNone(
        ".o-mail-AttachmentContainer:eq(0) .o-mail-AttachmentButtons button[title='Download']"
    );
    await waitFor(
        ".o-mail-AttachmentContainer:eq(1) .o-mail-AttachmentButtons button[title='Download']:count(1)"
    );
    await waitFor(`.o-mail-AttachmentButtons a[title='Open Link'][target='_blank']:count(1)`);
});

test("clicking on the delete attachment button multiple times should do the rpc only once", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.txt",
        mimetype: "text/plain",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    onRpcBefore("/mail/attachment/delete", () => expect.step("attachment_unlink"));
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-Attachment-unlink");
<<<<<<< 89d7c674ade2860c17f05496d4e31b1e55ec2b6f
    await click(".modal-footer .btn-primary");
    await click(".modal-footer .btn-primary");
    await click(".modal-footer .btn-primary");
    await waitForNone(".o-mail-Attachment-unlink");
||||||| cc66c106151cd9570c054f4403a2dc6ab66bd357
    await click(".modal-footer .btn-primary");
    await click(".modal-footer .btn-primary");
    await click(".modal-footer .btn-primary");
    await contains(".o-mail-Attachment-unlink", { count: 0 });
=======
    await click(".modal-footer .btn-danger");
    await click(".modal-footer .btn-danger");
    await click(".modal-footer .btn-danger");
    await contains(".o-mail-Attachment-unlink", { count: 0 });
>>>>>>> 43eb787620e50b55c7a5b686e0ae8a49a80bfd89
    await expect.waitForSteps(["attachment_unlink"]); // The unlink method must be called once
});

test("clicking on the delete attachment button multiple times in composer should do the rpc only once", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const text = new File(["hello, world"], "text.txt", { type: "text/plain" });
    let resolveDelete;
    const deletePromise = new Promise((resolve) => {
        resolveDelete = resolve;
    });
    onRpcBefore("/mail/attachment/delete", async () => {
        expect.step("attachment_unlink");
        await deletePromise;
    });
    await start();
    await openDiscuss(channelId);
    await inputFiles(".o-mail-Composer .o_input_file", [text]);
    await waitFor(
        ".o-mail-Composer-footer .o-mail-AttachmentList .o-mail-AttachmentContainer:not(.o-isUploading):contains(text.txt):count(1)"
    );
    await click(".o-mail-Attachment-unlink");
    await click(".o-mail-Attachment-unlink");
    resolveDelete();
    // Let the pending deletion settle, so any extra rpc has been registered.
    await waitForNone(".o-mail-Attachment-unlink");
    await expect.waitForSteps(["attachment_unlink"]); // The unlink method must be called once
});

test("deleting an attachment keeps it on access error and drops it when not found", async () => {
    expect.errors(1);
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "channel1" });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.txt",
        mimetype: "text/plain",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
    });
    let throwAccessError = true;
    onRpc("/mail/attachment/delete", () => {
        if (throwAccessError) {
            throw makeServerError({
                errorName: "odoo.exceptions.AccessError",
                message: "You are not allowed to delete this attachment.",
            });
        }
        throw makeServerError({ errorName: "werkzeug.exceptions.NotFound" });
    });
    await start();
    await openDiscuss(channelId);
<<<<<<< 89d7c674ade2860c17f05496d4e31b1e55ec2b6f
    await waitFor(".o-mail-AttachmentCard:text('test.txt'):count(1)");
    await contains(".o-mail-Attachment-unlink:count(1)").click();
    await contains(".o_dialog button:text('Delete Attachment'):count(1)").click();
||||||| cc66c106151cd9570c054f4403a2dc6ab66bd357
    await contains(".o-mail-AttachmentCard:text('test.txt')");
    await click(".o-mail-Attachment-unlink");
    await click(".o_dialog button:text('Delete Attachment')");
=======
    await contains(".o-mail-AttachmentCard:text('test.txt')");
    await click(".o-mail-Attachment-unlink");
    await click(".o_dialog button:text('Delete')");
>>>>>>> 43eb787620e50b55c7a5b686e0ae8a49a80bfd89
    await expect.waitForErrors(["RPC_ERROR: You are not allowed to delete this attachment."]);
    await waitFor(
        ".o_error_dialog p:text('You are not allowed to delete this attachment.'):count(1)"
    );
    expect(".o-mail-AttachmentCard:text('test.txt')").toHaveCount(1);
    await contains(".o_error_dialog button:text('Close'):count(1)").click();
    await waitForNone(".o_error_dialog");

    throwAccessError = false;
<<<<<<< 89d7c674ade2860c17f05496d4e31b1e55ec2b6f
    await contains(".o-mail-Attachment-unlink:count(1)").click();
    await contains(".o_dialog button:text('Delete Attachment'):count(1)").click();
    await waitFor(
        ".o_notification:has(.o_notification_bar.bg-danger):text('Attachment not found'):count(1)"
||||||| cc66c106151cd9570c054f4403a2dc6ab66bd357
    await click(".o-mail-Attachment-unlink");
    await click(".o_dialog button:text('Delete Attachment')");
    await contains(
        ".o_notification:has(.o_notification_bar.bg-danger):has(.o_notification_content:text('Attachment not found'))"
=======
    await click(".o-mail-Attachment-unlink");
    await click(".o_dialog button:text('Delete')");
    await contains(
        ".o_notification:has(.o_notification_bar.bg-danger):has(.o_notification_content:text('Attachment not found'))"
>>>>>>> 43eb787620e50b55c7a5b686e0ae8a49a80bfd89
    );
    await waitForNone(".o-mail-AttachmentCard:text('test.txt')");
});

test("delete button on another author's attachment follows write access on the record", async () => {
    const pyEnv = await startServer();
    const authorId = pyEnv["res.partner"].create({ name: "Other author" });
    const writablePartnerId = pyEnv["res.partner"].create({});
    const readonlyPartnerId = pyEnv["res.partner"].create({ hasWriteAccess: false });
    for (const [partnerId, attachmentName] of [
        [writablePartnerId, "writable.txt"],
        [readonlyPartnerId, "readonly.txt"],
    ]) {
        const attachmentId = pyEnv["ir.attachment"].create({
            name: attachmentName,
            mimetype: "text/plain",
            res_id: partnerId,
            res_model: "res.partner",
        });
        pyEnv["mail.message"].create({
            attachment_ids: [attachmentId],
            author_id: authorId,
            body: "<p>Test</p>",
            model: "res.partner",
            res_id: partnerId,
        });
    }
    await start();
    await openFormView("res.partner", writablePartnerId);
    await waitFor(".o-mail-AttachmentContainer[title='writable.txt']:count(1)");
    expect(".o-mail-Attachment-unlink").toHaveCount(1);
    await openFormView("res.partner", readonlyPartnerId);
    await waitFor(".o-mail-AttachmentContainer[title='readonly.txt']:count(1)");
    expect(".o-mail-AttachmentButtons button[title='Download']").toHaveCount(1);
    await waitForNone(".o-mail-Attachment-unlink");
});

test("view attachment", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.png",
        mimetype: "image/png",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentImage:count(1)");
    await contains(".o-mail-AttachmentImage:count(1)").click();
    await waitFor(".o-FileViewer-header i[title='Image']:count(1)");
});

test("triggers GET on download attachment from the file viewer", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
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
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-AttachmentImage");
    await waitFor(".o-FileViewer:count(1)");
    mockFetch((input, init) => {
        expect.step(`${init.method} ${new URL(input, getOrigin()).pathname}`);
        return new Blob(["test"], { type: "image/png" });
    });
    await click(".o-FileViewer-header [title='Download']");
    // Attachment routes of discuss channels only allow GET, a POST download
    // would be rejected with "405 Method Not Allowed".
    await expect.waitForSteps([`GET /web/image/${attachmentId}`]);
});

test("can view pdf url", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "url.pdf.example",
        mimetype: "application/pdf",
        type: "url",
        url: "https://pdfobject.com/pdf/sample.pdf",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await contains(".o-mail-AttachmentCard-info:text('url.pdf.example'):count(1)").click();
    await waitFor(".o-FileViewer:count(1)");
    await waitFor(
        `iframe.o-FileViewer-view[data-src="/web/static/lib/pdfjs/web/viewer.html?file=${encodeURIComponent(
            `${getOrigin()}/web/content/${attachmentId}?access_token=${attachmentId}&filename=url.pdf.example`
        )}#pagemode=none"]:count(1)`
    );
});

test("close attachment viewer", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.png",
        mimetype: "image/png",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentImage:count(1)");
    await contains(".o-mail-AttachmentImage:count(1)").click();
    await waitFor(".o-FileViewer:count(1)");
    await contains(".o-FileViewer button[aria-label='Close']:count(1)").click();
    await waitForNone(".o-FileViewer");
});

test("[technical] does not crash when the viewer is closed before image load", async () => {
    /**
     * When images are displayed using "src" attribute for the 1st time, it fetches the resource.
     * In this case, images are actually displayed (fully fetched and rendered on screen) when
     * "<image>" intercepts "load" event.
     *
     * Current code needs to be aware of load state of image, to display spinner when loading
     * and actual image when loaded. This test asserts no crash from mishandling image becoming
     * loaded from being viewed for 1st time, but viewer being closed while image is loading.
     */
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.png",
        mimetype: "image/png",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await click(".o-mail-AttachmentImage");
    await waitFor(".o-FileViewer-viewImage:count(1)");
    await click(".o-FileViewer button[aria-label='Close']");
    // Simulate image becoming loaded.
    expect(() => {
        document
            .querySelector(".o-FileViewer-viewImage")
            .dispatchEvent(new Event("load", { bubbles: true }));
    }).not.toThrow();
});

test("plain text file is viewable", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.txt",
        mimetype: "text/plain",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentContainer.o-viewable:count(1)");
});

test("HTML file is viewable", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.html",
        mimetype: "text/html",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentContainer.o-viewable:count(1)");
});

test("ODT file is not viewable", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.odt",
        mimetype: "application/vnd.oasis.opendocument.text",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentContainer:not(.o-viewable):count(1)");
});

test("DOCX file is not viewable", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.docx",
        mimetype: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentContainer:not(.o-viewable):count(1)");
});

test("should not view attachment from click on non-viewable attachment in list containing a viewable attachment", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const [attachmentId_1, attachmentId_2] = pyEnv["ir.attachment"].create([
        {
            name: "test.png",
            mimetype: "image/png",
        },
        {
            name: "test.odt",
            mimetype: "application/vnd.oasis.opendocument.text",
        },
    ]);
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId_1, attachmentId_2],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentContainer[title='test.png'].o-viewable:count(1)");
    await waitFor(".o-mail-AttachmentContainer:not(.o-viewable):has(:text('test.odt')):count(1)");
    await contains(".o-mail-AttachmentContainer:has(:text('test.odt')):count(1)").click();
    // weak test, no guarantee that we waited long enough for the potential file viewer to show
    await waitForNone(".o-FileViewer");
    await contains(".o-mail-AttachmentContainer[title='test.png']:count(1)").click();
    await waitFor(".o-FileViewer:count(1)");
});

test("img file has proper src in discuss.channel", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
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
    await start();
    await openDiscuss(channelId);
    await waitFor(
        `.o-mail-AttachmentContainer[title='test.png'] img[data-src*='${getOrigin()}/web/image/${attachmentId}?access_token=${attachmentId}&filename=test.png']:count(1)`
    );
});

test("download url of non-viewable binary file", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.o",
        mimetype: "application/octet-stream",
        type: "binary",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor("[data-icon='download']:count(1)");

    patch(downloadFile, {
        _download: (data) => {
            expect(data).toBe(
                `${getOrigin()}/web/content/${attachmentId}?access_token=${attachmentId}&filename=test.o&download=true`
            );
        },
    });
    await click("[data-icon='download']");
});

test("check actions in mobile view", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.txt",
        mimetype: "text/plain",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    mockUserAgent("android");
    expect(isMobileOS()).toBe(true);
    await click(".o-mail-AttachmentContainer [title='Actions']");
    await waitFor(".dropdown-item:text('Remove'):count(1)");
    await waitFor(".dropdown-item:text('Download'):count(1)");
});

test("view and play audio attachment", async () => {
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({
        channel_type: "channel",
        name: "channel1",
    });
    const attachmentId = pyEnv["ir.attachment"].create({
        name: "test.ogg",
        mimetype: "audio/ogg",
    });
    pyEnv["mail.message"].create({
        attachment_ids: [attachmentId],
        body: "<p>Test</p>",
        model: "discuss.channel",
        res_id: channelId,
        message_type: "comment",
    });
    await start();
    await openDiscuss(channelId);
    await waitFor(".o-mail-AttachmentCard:count(1)");
    await contains(".o-mail-AttachmentCard:count(1)").click();
    await waitFor(".o-FileViewer audio:count(1)");
});

test("attachment inlined in the body is not listed", async () => {
    const pyEnv = await startServer();
    const [inlinedAttachmentId, attachmentId] = pyEnv["ir.attachment"].create([
        { mimetype: "image/png", name: "inlined.png" },
        { mimetype: "image/png", name: "listed.png" },
    ]);
    pyEnv["mail.message"].create({
        attachment_ids: [inlinedAttachmentId, attachmentId],
        body: `<p><img data-attachment-id="${inlinedAttachmentId}"></p>`,
        message_type: "comment",
        model: "res.partner",
        res_id: serverState.partnerId,
    });
    await start();
    await openFormView("res.partner", serverState.partnerId);
    await waitFor(".o-mail-Message .o-mail-AttachmentContainer[title='listed.png']:count(1)");
    await waitFor(".o-mail-Message .o-mail-AttachmentContainer:count(1)");
});
