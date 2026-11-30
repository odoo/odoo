import {
    contains,
    defineMailModels,
    inputFiles,
    openDiscuss,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";
import { StorePlugin } from "@mail/core/common/store_plugin";
import { describe, expect, test } from "@odoo/hoot";
import { getService } from "@web/../tests/web_test_helpers";
import { Attachment } from "@mail/core/common/attachment_model";
import { patch } from "@web/core/utils/patch";

describe.current.tags("desktop");
defineMailModels();

test("Attachment model properties", async () => {
    await start();
    const attachment = getService(StorePlugin).store["ir.attachment"].insert({
        id: 750,
        mimetype: "text/plain",
        name: "test.txt",
    });
    expect(attachment.isText).toBe(true);
    expect(attachment.isViewable).toBe(true);
    expect(attachment.mimetype).toBe("text/plain");
    expect(attachment.name).toBe("test.txt");
    expect(attachment.extension).toBe("txt");
});

test("uploading a PDF generates the thumbnail of the uploaded attachment only", async () => {
    patch(Attachment.prototype, {
        setThumbnail() {
            expect.step(`setThumbnail:${this.id}`);
        },
    });
    const pyEnv = await startServer();
    const channelId = pyEnv["discuss.channel"].create({ name: "General" });
    const pdf = new File(["%PDF-1.4"], "file.pdf", { type: "application/pdf" });
    await start();
    await openDiscuss(channelId);
    await inputFiles(".o-mail-Composer .o_input_file", [pdf]);
    await contains(".o-mail-AttachmentContainer:not(.o-isUploading):contains(file.pdf)");
    // not the temporary attachment shown during the upload, without has_thumbnail
    const [attachmentId] = pyEnv["ir.attachment"].search([["name", "=", "file.pdf"]]);
    expect.verifySteps([`setThumbnail:${attachmentId}`]);
});
