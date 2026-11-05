import { describe, expect, test } from "@odoo/hoot";
import { click, dblclick, press, waitFor, waitForNone } from "@odoo/hoot-dom";
import { animationFrame, Deferred, tick } from "@odoo/hoot-mock";
import { contains, makeMockEnv, mockService, onRpc, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { session } from "@web/session";
import { setupEditor } from "./_helpers/editor";
import { getContent } from "./_helpers/selection";
import { insertText } from "./_helpers/user_actions";
import { expectElementCount } from "./_helpers/ui_expectations";
import { delay } from "@web/core/utils/concurrency";
import { ImageSelector } from "@html_editor/main/media/media_dialog/image_selector";

test("Can replace an image", async () => {
    onRpc("ir.attachment", "search_read", () => [
        {
            id: 1,
            name: "logo",
            mimetype: "image/png",
            image_src: "/web/static/img/logo2.png",
            access_token: false,
            public: true,
        },
    ]);
    const env = await makeMockEnv();
    await setupEditor(`<p> <img class="img-fluid" src="/web/static/img/logo.png"> </p>`, { env });
    expect("img[src='/web/static/img/logo.png']").toHaveCount(1);
    await click("img");
    await tick(); // selectionchange
    await waitFor(".o-we-toolbar");
    expect("button[name='replace_image']").toHaveCount(1);
    await click("button[name='replace_image']");
    await animationFrame();
    await click("img.o_we_attachment_highlight");
    await animationFrame();
    expect("img[src='/web/static/img/logo.png']").toHaveCount(0);
    expect("img[src='/web/static/img/logo2.png']").toHaveCount(1);
});

test("Replace an image with link by a document should remove the link", async () => {
    onRpc("/web/dataset/call_kw/ir.attachment/search_read", () => [
        {
            id: 1,
            name: "file.txt",
            mimetype: "text/plain",
            public: true,
            image_src: "",
        },
    ]);
    const env = await makeMockEnv();
    await setupEditor(
        `<p><a href="http://test.com"><img class="img-fluid" src="/web/static/img/logo.png"></a></p>`,
        { env }
    );
    expect("img[src='/web/static/img/logo.png']").toHaveCount(1);
    await click("img");
    await tick(); // selectionchange
    await waitFor(".o-we-toolbar");
    expect("button[name='replace_image']").toHaveCount(1);
    await click("button[name='replace_image']");
    await animationFrame();
    await click(".nav-link:contains('Documents')");
    await animationFrame();
    await click(".o_we_attachment_highlight");
    expect(".odoo-editor-editable .o_file_box a:contains('file.txt')").toHaveCount(1);
    expect("img[src='/web/static/img/logo.png']").toHaveCount(0);
    expect("p a[href='http://test.com']").toHaveCount(0);
});

test("Replace an image by icon should remove invalid classes", async () => {
    onRpc("ir.attachment", "search_read", () => []);
    const env = await makeMockEnv();
    await setupEditor(`<p><img class="img-fluid w-100" src="/web/static/img/logo.png"></p>`, {
        env,
    });
    expect("img[src='/web/static/img/logo.png']").toHaveCount(1);
    expect("img[src='/web/static/img/logo.png']").toHaveClass("img-fluid w-100");
    await click("img");
    await tick(); // selectionchange
    await waitFor(".o-we-toolbar");
    expect("button[name='replace_image']").toHaveCount(1);
    await click("button[name='replace_image']");
    await animationFrame();
    await click(".nav-link:contains('Icons')");
    await animationFrame();
    await click("span.fa-envelope-o");
    await animationFrame();
    expect("img[src='/web/static/img/logo.png']").toHaveCount(0);
    expect("p > span.fa-envelope-o").toHaveCount(1);
    expect("p > span.fa-envelope-o").not.toHaveClass("img-fluid");
    expect("p > span.fa-envelope-o").not.toHaveClass("w-100");
});

test.tags("focus required");
test("Selection is collapsed after the image after replacing it", async () => {
    onRpc("ir.attachment", "search_read", () => [
        {
            id: 1,
            name: "logo",
            mimetype: "image/png",
            image_src: "/web/static/img/logo2.png",
            access_token: false,
            public: true,
        },
    ]);
    const env = await makeMockEnv();
    const { el } = await setupEditor(
        `<p>abc<img class="img-fluid" src="/web/static/img/logo.png">def</p>`,
        { env }
    );
    await click("img");
    await waitFor(".o-we-toolbar");
    expect("button[name='replace_image']").toHaveCount(1);
    await click("button[name='replace_image']");
    await animationFrame();
    await click("img.o_we_attachment_highlight");
    await animationFrame();
    expect(getContent(el).replace(/<img.*?>/, "<img>")).toBe("<p>abc<img>[]def</p>");
});

test("should not preserve image styles when replacing an image with an icon", async () => {
    onRpc("ir.attachment", "search_read", () => []);
    const { el } = await setupEditor(
        `<p><img class="img-fluid" src="/web/static/img/logo.png" style="width: 25%; transform: scaleX(2) scaleY(1);"></p>`
    );
    expect("img[src='/web/static/img/logo.png']").toHaveCount(1);
    await click("img");
    await tick(); // selectionchange
    await waitFor(".o-we-toolbar");
    expect("button[name='replace_image']").toHaveCount(1);
    await click("button[name='replace_image']");
    await animationFrame();
    await click(".nav-link:contains('Icons')");
    await animationFrame();
    await click(".fa-glass");
    await animationFrame();
    expect(getContent(el).replace(/<img.*?>/, "<img>")).toBe(
        `<p>\ufeff<span class="fa fa-glass" style="" contenteditable="false">\u200b</span>[]\ufeff</p>`
    );
});

test("should not preserve image shape classes when replacing an image with an icon", async () => {
    onRpc("ir.attachment", "search_read", () => []);
    const { el } = await setupEditor(
        `<p><img class="img-fluid rounded rounded-circle shadow img-thumbnail" src="/web/static/img/logo.png"></p>`
    );
    expect("img[src='/web/static/img/logo.png']").toHaveCount(1);
    await click("img");
    await tick(); // selectionchange
    await expectElementCount(".o-we-toolbar button[name='replace_image']", 1);
    await click("button[name='replace_image']");
    await animationFrame();
    await click(".nav-link:contains('Icons')");
    await animationFrame();
    await click(".fa-glass");
    await animationFrame();
    expect(getContent(el).replace(/<img.*?>/, "<img>")).toBe(
        `<p>\ufeff<span class="fa fa-glass" contenteditable="false">\u200b</span>[]\ufeff</p>`
    );
});

test.tags("focus required");
test("Can insert an image, and selection should be collapsed after it", async () => {
    onRpc("ir.attachment", "search_read", () => [
        {
            id: 1,
            name: "logo",
            mimetype: "image/png",
            image_src: "/web/static/img/logo2.png",
            access_token: false,
            public: true,
        },
    ]);
    const env = await makeMockEnv();
    const { editor, el } = await setupEditor("<p>a[]bc</p>", { env });
    await insertText(editor, "/image");
    await animationFrame();
    await expectElementCount(".o-we-powerbox", 1);
    await press("Enter");
    await animationFrame();
    await click("img.o_we_attachment_highlight");
    await animationFrame();
    expect("img[src='/web/static/img/logo2.png']").toHaveCount(1);
    expect(getContent(el).replace(/<img.*?>/, "<img>")).toBe("<p>a<img>[]bc</p>");
});

test("press escape to close media dialog", async () => {
    onRpc("ir.attachment", "search_read", () => []);
    const env = await makeMockEnv();
    const { editor, el } = await setupEditor("<p>a[]bc</p>", { env });
    await insertText(editor, "/image");
    await waitFor(".o-we-powerbox");
    await press("Enter");
    await animationFrame();
    expect(".modal .o_select_media_dialog .o_we_search").toBeFocused();

    await press("escape");
    await animationFrame();
    expect(".modal .o_select_media_dialog").toHaveCount(0);
    expect(getContent(el)).toBe("<p>a[]bc</p>");
});

describe("Powerbox search keywords", () => {
    test("Image and Icon are keywords for the Media command", async () => {
        const { editor } = await setupEditor("<p>[]<br></p>");
        await insertText(editor, "/");
        for (const word of ["image", "icon"]) {
            await insertText(editor, word);
            await animationFrame();
            expect(".active .o-we-command-name").toHaveText("Media");
            // delete the keyword to try the next one
            for (let i = 0; i < word.length; i++) {
                await press("backspace");
            }
        }
    });
});

test("cropper should not open for external image", async () => {
    onRpc("/html_editor/get_image_info", () => ({
        original: false,
    }));

    await setupEditor(
        `<p>[<img src="https://download.odoocdn.com/icons/website/static/description/icon.png">]</p>`
    );
    const imageTransform = await waitFor('div[name="image_transform"] > .btn');
    imageTransform.click();

    const imageCrop = await waitFor('.btn[name="image_crop"]');
    imageCrop.click();

    await waitFor(".o_notification_manager .o_notification", { timeout: 1500 });
    expect("img.o_we_cropper_img").toHaveCount(0);
});

test("Image cropper disappear on backspace", async () => {
    onRpc("/html_editor/get_image_info", () => ({
        original: {
            image_src: "#",
        },
    }));
    onRpc("/web/image/__odoo__unknown__src__/", async () => {
        await delay(50);
        return {};
    });

    await setupEditor(`<p>[<img src="#">]</p>`);
    const cropButton = await waitFor(".o-we-toolbar .btn[name='image_crop']");
    cropButton.click();
    await waitFor(".o_we_crop_widget", { timeout: 1500 });
    expect("img.o_we_cropper_img").toHaveCount(1);
    press("backspace");
    await waitForNone(".o_we_crop_widget", { timeout: 1500 });
    expect("img.o_we_cropper_img").toHaveCount(0);
});

test("double-click on image in Media Dialog executes onClickAttachment only once", async () => {
    onRpc("ir.attachment", "search_read", () => [
        {
            id: 1,
            name: "logo",
            mimetype: "image/png",
            image_src: "/web/static/img/logo2.png",
            access_token: false,
            public: true,
        },
    ]);

    let executionCount = 0;
    patchWithCleanup(ImageSelector.prototype, {
        selectAttachment(attachment) {
            executionCount++;
            return super.selectAttachment(attachment);
        },
    });

    const env = await makeMockEnv();
    await setupEditor(`<p><img class="img-fluid" src="/web/static/img/logo.png"></p>`, { env });
    await click("img");
    await waitFor(".o-we-toolbar");
    await click("button[name='replace_image']");
    await animationFrame();
    await dblclick(".o_existing_attachment_cell");
    expect(executionCount).toBe(1);
});

test("documents tab domain excludes uploaded fonts and their css", async () => {
    onRpc("ir.attachment", "search_read", ({ kwargs }) => {
        const domain = JSON.stringify(kwargs.domain);
        if (
            domain.includes('"!",["mimetype","=like","font/%"]') &&
            domain.includes('["description","not like","CSS font face for"]') &&
            domain.includes('["name","!=","googleFontMetadata"]')
        ) {
            expect.step("fonts excluded from attachments domain");
        }
        return [];
    });
    const env = await makeMockEnv();
    await setupEditor(`<p><img class="img-fluid" src="/web/static/img/logo.png"></p>`, { env });
    await click("img");
    await waitFor(".o-we-toolbar");
    await click("button[name='replace_image']");
    await animationFrame();
    await click(".nav-link:contains('Documents')");
    expect.verifySteps(["fonts excluded from attachments domain"]);
});

test("should show a loader and disable the button while uploading from URL", async () => {
    onRpc("ir.attachment", "search_read", () => []);
    const uploadDeferred = new Deferred();
    patchWithCleanup(ImageSelector.prototype, {
        async validateUrl() {
            return { isValidUrl: true, isValidFileFormat: true };
        },
        uploadUrl: () => uploadDeferred,
    });
    const env = await makeMockEnv();
    const { editor } = await setupEditor("<p>a[]bc</p>", { env });
    await insertText(editor, "/image");
    await waitFor(".o-we-powerbox");
    await press("Enter");
    await contains(".o_upload_media_url_button").click();
    await contains(".o_we_url_input").edit("https://www.odoo.com/image.png", { confirm: false });
    await waitFor(".o_we_url_success");

    await click(".o_upload_media_url_button");
    await animationFrame();
    expect(".o_upload_media_url_button").not.toBeEnabled();
    expect(".o_we_url_loading").toHaveCount(1);

    uploadDeferred.resolve();
    await waitForNone(".o_we_url_loading");
});

test("file larger than 3/4 of the max upload size is not uploaded", async () => {
    patchWithCleanup(session, { max_file_upload_size: 4 });
    mockService("notification", { add: (message) => expect.step(message) });
    onRpc("/html_editor/attachment/add_data", () => expect.step("add_data"));
    const env = await makeMockEnv();
    // The 4 byte file is 8 bytes in base64, over the 4 byte limit.
    const file = new File(["test"], "test.txt", { type: "text/plain" });
    await env.services.upload.uploadFiles([file], {});
    expect.verifySteps([
        "The selected file (4B) is larger than the maximum allowed file size (3B).",
    ]);
});
