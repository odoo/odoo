import { EDITABLE_MEDIA_CLASS } from "@html_editor/utils/dom_info";
import { describe, expect, test } from "@odoo/hoot";
import { click, dblclick, press, waitFor, waitForNone } from "@odoo/hoot-dom";
import { animationFrame, Deferred, tick } from "@odoo/hoot-mock";
import {
    contains,
    makeMockEnv,
    mockService,
    mountWithCleanup,
    onRpc,
    patchWithCleanup,
} from "@web/../tests/web_test_helpers";
import { session } from "@web/session";
import { cleanHints } from "./_helpers/dispatch";
import { base64Img, setupEditor, testEditor } from "./_helpers/editor";
import { getContent } from "./_helpers/selection";
import { expectElementCount } from "./_helpers/ui_expectations";
import { deleteBackward, deleteForward, insertText } from "./_helpers/user_actions";
import { delay } from "@web/core/utils/concurrency";
import { ImageCrop } from "@html_editor/main/media/image_crop";
import { ImageSelector } from "@html_editor/main/media/media_dialog/image_selector";
import { VideoSelector } from "@html_editor/main/media/media_dialog/video_selector";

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
    await click(".o_existing_attachment_cell .o_button_area");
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
    await click(".o_we_attachment_highlight .o_button_area");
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
    await click(".o_existing_attachment_cell .o_button_area");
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
        `<p>\ufeff[<span class="fa fa-glass" style="" contenteditable="false">\u200b</span>]\ufeff</p>`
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
        `<p>\ufeff[<span class="fa fa-glass" contenteditable="false">\u200b</span>]\ufeff</p>`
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
    await click(".o_existing_attachment_cell .o_button_area");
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

describe("(non-)editable media", () => {
    describe.tags("desktop");
    describe("toolbar", () => {
        test("toolbar should open when clicking on an image in an editable context", async () => {
            const { editor } = await setupEditor(
                `<div contenteditable="true"><img src="${base64Img}"></div>`
            );
            await click("img");
            await animationFrame();
            await expectElementCount(".o-we-toolbar", 1);
            // Now pressing the delete button should remove the image.
            await click(".o-we-toolbar button[name='image_delete']");
            cleanHints(editor);
            expect(getContent(editor.editable)).toBe(
                `<div contenteditable="true" class="o-paragraph">[]<br></div>`
            );
        });
        test("toolbar should not open when clicking on an image in an non-editable context", async () => {
            const { editor } = await setupEditor(
                `<div contenteditable="false"><img src="${base64Img}"></div>`
            );
            await click("img");
            await animationFrame();
            await expectElementCount(".o-we-toolbar", 0);
            expect(getContent(editor.editable)).toBe(
                `<p data-selection-placeholder=""><br></p><div contenteditable="false">[<img src="${base64Img}">]</div><p data-selection-placeholder=""><br></p>`
            );
        });
        test("toolbar should open when clicking on an editable image in a non-editable context", async () => {
            const { editor } = await setupEditor(
                `<div contenteditable="false"><img src="${base64Img}" class="${EDITABLE_MEDIA_CLASS}"></div>`
            );
            await click("img");
            await animationFrame();
            await expectElementCount(".o-we-toolbar", 1);
            // Now pressing the delete button should remove the image.
            await click(".o-we-toolbar button[name='image_delete']");
            expect(getContent(editor.editable)).toBe(
                `<p data-selection-placeholder=""><br></p><div contenteditable="false">[]<br></div><p data-selection-placeholder=""><br></p>`
            );
        });
    });
    describe("delete", () => {
        test("delete should remove an image in an editable context (1)", async () => {
            const contentBefore = `<div contenteditable="true"><img src="${base64Img}"></div>`;
            const contentAfter = `<div contenteditable="true">[]<br></div>`;
            // Forward
            await testEditor({
                contentBefore,
                stepFunction: async (editor) => {
                    await click("img");
                    deleteForward(editor);
                },
                contentAfter,
            });
        });
        test("delete should remove an image in an editable context (2)", async () => {
            const contentBefore = `<div contenteditable="true"><img src="${base64Img}"></div>`;
            const contentAfter = `<div contenteditable="true">[]<br></div>`;
            // Backward
            await testEditor({
                contentBefore,
                stepFunction: async (editor) => {
                    await click("img");
                    deleteBackward(editor);
                },
                contentAfter,
            });
        });
        test("delete should not remove an image in an non-editable context (1)", async () => {
            const contentBefore = `<div contenteditable="false"><img src="${base64Img}"></div>`;
            // Forward
            await testEditor({
                contentBefore,
                stepFunction: async (editor) => {
                    await click("img");
                    deleteForward(editor);
                },
                contentAfter: `<div contenteditable="false">[<img src="${base64Img}">]</div>`,
            });
        });
        test("delete should not remove an image in an non-editable context (2)", async () => {
            const contentBefore = `<div contenteditable="false"><img src="${base64Img}"></div>`;
            // Backward
            await testEditor({
                contentBefore,
                stepFunction: async (editor) => {
                    await click("img");
                    deleteBackward(editor);
                },
                contentAfter: `<div contenteditable="false">[<img src="${base64Img}">]</div>`,
            });
        });
        test("delete should remove an editable image in a non-editable context (1)", async () => {
            const contentBefore = `<div contenteditable="false"><img src="${base64Img}" class="${EDITABLE_MEDIA_CLASS}"></div>`;
            const contentAfter = `<div contenteditable="false">[]<br></div>`;
            // Forward
            await testEditor({
                contentBefore,
                stepFunction: async (editor) => {
                    await click("img");
                    deleteForward(editor);
                },
                contentAfter,
            });
        });
        test("delete should remove an editable image in a non-editable context (2)", async () => {
            const contentBefore = `<div contenteditable="false"><img src="${base64Img}" class="${EDITABLE_MEDIA_CLASS}"></div>`;
            const contentAfter = `<div contenteditable="false">[]<br></div>`;
            // Backward
            await testEditor({
                contentBefore,
                stepFunction: async (editor) => {
                    await click("img");
                    deleteBackward(editor);
                },
                contentAfter,
            });
        });
    });
});

test("cropper should not open for external image", async () => {
    onRpc("/html_editor/get_image_info", () => ({
        original: false,
    }));

    await setupEditor(
        `<p>[<img src="https://download.odoocdn.com/icons/website/static/description/icon.png">]</p>`
    );
    const imageTransform = await waitFor('button[name="image_transform"]');
    imageTransform.click();

    const imageCrop = await waitFor('.btn[name="image_crop"]');
    imageCrop.click();

    await waitFor(".o_notification_manager .o_notification", { timeout: 1500 });
    expect("img.o_we_cropper_img").toHaveCount(0);
});

/**
 * Returns a promise resolved once `ImageCrop.show` has completed, i.e. once
 * the cropper library bundle has been fetched and the cropper is ready.
 *
 * @returns {Promise<void>}
 */
function waitForCropperReady() {
    return new Promise((resolve) => {
        patchWithCleanup(ImageCrop.prototype, {
            async show(...args) {
                await super.show(...args);
                resolve();
            },
        });
    });
}

test("Image cropper disappear on backspace", async () => {
    const base64Image =
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII=";

    // This promise is needed to ensure that the `show` method has completed
    // before destroying the cropper as it sets `isCropperActive` true
    // at the end. In `closeCropper` method `isCropperActive` must be true
    // to close the cropper.
    const cropperReadyPromise = waitForCropperReady();
    // Mock backend image RPCs
    onRpc("/html_editor/get_image_info", async () => {
        await delay(50);
        return {
            original: { image_src: base64Image },
        };
    });
    await setupEditor(`<p>[<img src="${base64Image}">]</p>`);
    const cropButton = await waitFor(".o-we-toolbar .btn[name='image_crop']");
    cropButton.click();
    await waitFor(".o_we_crop_widget", { timeout: 1500 });
    expect("img.o_we_cropper_img").toHaveCount(1);
    await cropperReadyPromise;
    press("backspace");
    await waitForNone(".o_we_crop_widget", { timeout: 1500 });
    expect("img.o_we_cropper_img").toHaveCount(0);
});

test("shape remain present in cropper preview", async () => {
    const base64Image =
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII=";
    const cropperReadyPromise = waitForCropperReady();
    // Mock backend image RPCs
    onRpc("/html_editor/get_image_info", async () => ({
        original: { image_src: base64Image },
    }));

    await setupEditor(`
        <p>[<img src="${base64Image}">]</p>
    `);
    await waitFor(".o-we-toolbar");
    await click(".o-we-toolbar button[name='shape_rounded']");
    await expectElementCount(".o-we-toolbar button[name='shape_rounded'].active", 1);
    expect("img").toHaveClass("rounded");

    await click('.btn[name="image_crop"]');
    await cropperReadyPromise;
    expect(".cropper-face.cropper-move.rounded").toHaveCount(1);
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
    await dblclick(".o_existing_attachment_cell .o_button_area");
    expect(executionCount).toBe(1);
});

describe("video options", () => {
    const VIDEO_URL = "//www.youtube.com/embed/xyz?autoplay=1&mute=1";

    const mountVideoSelector = async () => {
        onRpc("/html_editor/video_url/data", () => ({
            platform: "youtube",
            embed_url: VIDEO_URL,
            video_id: "xyz",
            params: {},
        }));
        const media = document.createElement("div");
        media.dataset.oeExpression = VIDEO_URL;
        await mountWithCleanup(VideoSelector, {
            props: {
                media,
                selectMedia: () => {},
                errorMessages: () => {},
            },
        });
    };

    test("VideoOption supports boolean value prop (autoplay sync and toggle)", async () => {
        await mountVideoSelector();
        // `VideoOption` must accept it as `value` prop without a validation error.
        expect(".o_video_dialog_options input[name='switch']:checked").toHaveCount(1);
        // Toggling an enabled option off stores Boolean `false` in the state.
        await click(".o_video_dialog_options input[name='switch']:checked");
        expect(".o_video_dialog_options input[name='switch']:checked").toHaveCount(0);
    });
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
