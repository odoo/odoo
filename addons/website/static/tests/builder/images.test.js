import { setSelection } from "@html_editor/../tests/_helpers/selection";
import { describe, expect, test } from "@odoo/hoot";
import {
    advanceTime,
    animationFrame,
    click,
    dblclick,
    manuallyDispatchProgrammaticEvent,
    queryAll,
    queryFirst,
    queryOne,
    waitFor,
    waitForNone,
    setInputRange,
} from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
    setupWebsiteBuilderOeId,
} from "./website_helpers";
import { dummyBase64Img } from "@html_builder/../tests/helpers";
import { onRpcImg, testGifImg, testImg, testImgSrc, testSvgImg } from "./image_test_helpers";
import { expectElementCount } from "@html_editor/../tests/_helpers/ui_expectations";

defineWebsiteModels();

test("click on Image shouldn't open toolbar", async () => {
    const { getEditor } = await setupWebsiteBuilder(
        `<div><p>a</p><img class=a_nice_img src='${dummyBase64Img}'></div>`
    );
    const editor = getEditor();
    const p = editor.editable.querySelector("p");
    setSelection({ anchorNode: p, anchorOffset: 0, focusNode: p, focusOffset: 1 });
    await expectElementCount(".o-we-toolbar", 1);

    await contains(":iframe img.a_nice_img").click();
    await animationFrame();
    await expectElementCount(".o-we-toolbar", 0);
});

test("Double click on image and replace it", async () => {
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
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div><img class=a_nice_img src='${dummyBase64Img}'></div>`
    );
    expect(".modal-content").toHaveCount(0);
    await dblclick(":iframe img.a_nice_img");
    await animationFrame();
    expect(".modal-content:contains(Select a media) .o_upload_media_button").toHaveCount(1);
    expect("div.o-tooltip").toHaveCount(0);
    await contains(".o_select_media_dialog .o_button_area[aria-label='logo']").click();
    await waitSidebarUpdated();
    await waitForNone(".o_select_media_dialog");
    expect(".o_select_media_dialog").toHaveCount(0);
    expect(":iframe img").toHaveClass("o_modified_image_to_save");
    expect(".options-container[data-container-title='Image']").toHaveCount(1);
});

test("Do not save modified attachment for unprocessed images", async () => {
    onRpc("ir.attachment", "search_read", () => [
        {
            id: 1,
            name: "test",
            mimetype: "image/svg+xml",
            image_src: "/website/static/src/img/website_logo.svg",
            access_token: false,
            public: true,
        },
    ]);
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div><img class=a_nice_img src='${dummyBase64Img}'></div>`
    );
    await dblclick(":iframe img.a_nice_img");
    await animationFrame();
    await contains(".o_select_media_dialog .o_button_area[aria-label='test']").click();
    await waitSidebarUpdated();
    await waitForNone(".o_select_media_dialog");
    expect(":iframe img").not.toHaveClass("o_modified_image_to_save");
});

test("Keep the original image if the one resized by the media dialog is heavier", async () => {
    onRpc("ir.attachment", "search_read", () => [
        {
            id: 1,
            name: "text_image",
            mimetype: "image/webp",
            image_src: testImgSrc,
            access_token: false,
            public: true,
        },
    ]);
    // In a container, the suggested width is 690px. Resizing the image to that
    // width makes it heavier.
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div class="container"><img class=a_nice_img src='${dummyBase64Img}'></div>`
    );
    await dblclick(":iframe img.a_nice_img");
    await animationFrame();
    await contains(".o_select_media_dialog .o_button_area[aria-label='text_image']").click();
    await waitSidebarUpdated();
    await waitForNone(".o_select_media_dialog");

    expect(":iframe img").toHaveAttribute("src", testImgSrc);
    expect(":iframe img").not.toHaveClass("o_modified_image_to_save");
    expect(":iframe img").not.toHaveAttribute("data-resize-width");
    expect(":iframe img").not.toHaveAttribute("data-format-mimetype");
});

test("simple click on Image", async () => {
    await setupWebsiteBuilder(`<div><img class=a_nice_img src='${dummyBase64Img}'></div>`);
    await click(":iframe img.a_nice_img");
    await waitFor("div.o-tooltip");
    expect("div.o-tooltip").toHaveCount(1);
    await advanceTime(1600);
    expect("div.o-tooltip").toHaveCount(0);
});

test("double click on text", async () => {
    await setupWebsiteBuilder("<div><p class=text_class>Text</p></div>");
    expect(".modal-content").toHaveCount(0);
    await dblclick(":iframe .text_class");
    await animationFrame();
    expect(".modal-content").toHaveCount(0);
});

test("image should not be draggable", async () => {
    const { getEditor } = await setupWebsiteBuilder(
        `<div><p>a</p><img class=a_nice_img src='${dummyBase64Img}'></div>`
    );
    const editor = getEditor();
    const img = editor.editable.querySelector("img");

    const dragdata = new DataTransfer();
    const events = await manuallyDispatchProgrammaticEvent(img, "dragstart", {
        dataTransfer: dragdata,
    });

    expect(events.get("dragstart").defaultPrevented).toBe(true);
});

function pasteFile(editor, file) {
    const clipboardData = new DataTransfer();
    clipboardData.items.add(file);
    const pasteEvent = new ClipboardEvent("paste", { clipboardData, bubbles: true });
    editor.editable.dispatchEvent(pasteEvent);
}

function createBase64ImageFile(base64ImageData, filename) {
    const binaryImageData = atob(base64ImageData);
    const uint8Array = new Uint8Array(binaryImageData.length);
    for (let i = 0; i < binaryImageData.length; i++) {
        uint8Array[i] = binaryImageData.charCodeAt(i);
    }
    return new File([uint8Array], filename ?? "test_image.png", { type: "image/png" });
}

test("pasted/dropped images are converted to attachments on save in website editor", async () => {
    onRpc("/html_editor/attachment/add_data", async (request) => {
        const { params } = await request.json();
        expect(
            params.data ===
                "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII="
        ).toBe(true);
        expect(params.res_id).toBe(`${setupWebsiteBuilderOeId}`);
        expect(params.res_model).toBe("ir.ui.view");
        expect.step("add_data");
        return {
            image_src: "/web/static/img/logo.png",
            access_token: "1234",
            public: false,
        };
    });

    onRpc("ir.ui.view", "save", ({ args }) => {
        expect.step("save");
        expect(args[1]).toInclude('src="/web/static/img/logo.png?access_token=1234"');
        return true;
    });

    const { getEditor } = await setupWebsiteBuilder(`
        <section>
            <p>Text</p>
            <p><br></p>
            <p>More Text</p>
        </section>
    `);

    const editor = getEditor();

    // Paste image
    var p = queryOne(":iframe section > p:has(br)");
    setSelection({ anchorNode: p, anchorOffset: 0 });
    pasteFile(
        editor,
        createBase64ImageFile(
            "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII"
        )
    );

    // Check if image is set to be saved as attachment
    await waitFor(":iframe img.o_b64_image_to_save");
    expect(
        queryOne(":iframe img.o_b64_image_to_save").src.startsWith("data:image/png;base64,")
    ).toBe(true);

    // Save and check if image has been saved as attachment
    await contains(".o-snippets-top-actions button:contains(Save)").click();
    expect.verifySteps(["add_data", "save"]);
});

test("pasted/dropped images are converted to attachments on snippet save", async () => {
    const imageData =
        "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAIAQMAAAD+wSzIAAAABlBMVEX///+/v7+jQ3Y5AAAADklEQVQI12P4AIX8EAgALgAD/aNpbtEAAAAASUVORK5CYII";
    const imageSrcs = {
        "image-1.png": "/web/static/img/logo.png",
        "image-2.png": "/web/static/img/logo2.png",
    };
    onRpc("/html_editor/attachment/add_data", async (request) => {
        const { params } = await request.json();
        expect(params.data).toBe(imageData + "=");
        expect.step(`add_data ${params.name}`);
        return {
            image_src: imageSrcs[params.name],
            access_token: "1234",
            public: false,
        };
    });

    onRpc("ir.ui.view", "save_snippet", ({ kwargs }) => {
        expect.step("save snippet");
        expect(kwargs.arch).toInclude('src="/web/static/img/logo.png?access_token=1234"');
        return "Custom Cover";
    });

    onRpc("ir.ui.view", "save", ({ args }) => {
        expect.step("save");
        expect(args[1]).toInclude('src="/web/static/img/logo.png?access_token=1234"');
        expect(args[1]).toInclude('src="/web/static/img/logo2.png?access_token=1234"');
        return true;
    });

    const { getEditor } = await setupWebsiteBuilder(`
        <section data-snippet="s_cover" test-id="1">
            <p>Text</p>
            <p><br></p>
            <p>More Text</p>
        </section>
        <section data-snippet="s_cover" test-id="2">
            <p>Text</p>
            <p><br></p>
            <p>More Text</p>
        </section>
    `);

    const editor = getEditor();

    // Paste images
    let p = queryOne(":iframe section[test-id='1'] > p:has(br)");
    setSelection({ anchorNode: p, anchorOffset: 0 });
    pasteFile(editor, createBase64ImageFile(imageData, "image-1.png"));

    // Check if image is set to be saved as attachment
    expect(await waitFor(":iframe [test-id='1'] img.o_b64_image_to_save")).toHaveAttribute(
        "src",
        /^data:image\/png;base64,/
    );

    p = queryOne(":iframe section[test-id='2'] > p:has(br)");
    setSelection({ anchorNode: p, anchorOffset: 0 });
    pasteFile(editor, createBase64ImageFile(imageData, "image-2.png"));

    // Check if image is set to be saved as attachment
    expect(await waitFor(":iframe [test-id='2'] img.o_b64_image_to_save")).toHaveAttribute(
        "src",
        /^data:image\/png;base64,/
    );

    // Save snippet of section 1 and check if its image has been saved as attachment
    await contains(":iframe [test-id='1']").click();
    await contains("button.oe_snippet_save").click();
    await contains(".modal button:contains(Save)").click();
    await expect.waitForSteps(["add_data image-1.png", "save snippet"]);

    // Save and check if image of section 2 has been saved as attachment
    await contains(".o-snippets-top-actions button:contains(Save)").click();
    await expect.waitForSteps(["add_data image-2.png", "save"]);
});

describe("Image format/optimize", () => {
    test("Should format an image to be 512px", async () => {
        const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        const editor = getEditor();
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();
        await contains("[data-label='Format'] .dropdown").click();
        await waitFor('[data-action-id="setImageFormat"]');
        queryAll(`[data-action-id="setImageFormat"]`)
            .find((el) => el.textContent.includes("512px"))
            .click();
        // ensure the shape action has been applied
        await editor.shared.operation.next(() => {});

        const img = queryFirst(":iframe .test-options-target img");
        expect(":iframe .test-options-target img").toHaveAttribute("data-attachment-id", "1");
        expect(":iframe .test-options-target img").toHaveAttribute("data-original-id", "1");
        expect(":iframe .test-options-target img").toHaveAttribute("data-mimetype", "image/webp");
        expect(img.src.startsWith("data:image/webp;base64,")).toBe(true);
        await waitFor("[data-label='Format']");
        expect(queryFirst("[data-label='Format'] .dropdown").textContent).toMatch(/512px/);
    });
    test("Should convert an image to another format even if it makes it heavier", async () => {
        const originalSrc = "/web/static/img/logo2.png";
        onRpcImg(originalSrc);
        const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img src='${originalSrc}'
                data-attachment-id="1" data-original-id="1"
                data-original-src="${originalSrc}"
                data-mimetype-before-conversion="image/png"
                >
        </div>
    `);
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();
        await contains("[data-label='Format'] .dropdown").click();
        await waitFor('[data-action-id="setImageFormat"]');
        // Converting the image to webp at the same width makes it heavier.
        queryAll(`[data-action-id="setImageFormat"]`)
            .find((el) => el.textContent.includes("300px") && el.textContent.includes("webp"))
            .click();
        await waitSidebarUpdated();

        expect(":iframe .test-options-target img").toHaveAttribute(
            "src",
            /^data:image\/webp;base64,/
        );
    });
    test("should set the quality of an image to 50", async () => {
        const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        const editor = getEditor();

        const img = await waitFor(":iframe .test-options-target img");
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();
        await setInputRange(`[data-action-id="setImageQuality"] input`, 50);
        // ensure the shape action has been applied
        await editor.shared.operation.next(() => {});

        expect(img.dataset.quality).toBe("50");
    });
    test("Quality option does not disappear when a shape is applied on the image", async () => {
        onRpcImg("/html_builder/static/image_shapes/devices/iphone_front_portrait.svg");
        onRpc("/html_editor/get_image_info", () => ({
            attachment: { id: 1 },
            original: {
                id: 1,
                image_src: "/website/static/src/img/snippets_demo/s_text_image.webp",
                mimetype: "image/webp",
            },
        }));
        // The first img corresponds to a default image on which a shape has
        // been applied. The second one corresponds to a modified image on which
        // a shape has been applied. The last one corresponds to a case where
        // the mimetype information is not present (this case should not appear
        // in practice but the system should be robust to this case as the
        // backend has all the information needed to work correctly).
        const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img src='${dummyBase64Img}'
                data-attachment-id="1" data-original-id="1"
                data-original-src="/website/static/src/img/snippets_demo/s_text_image.webp"
                data-mimetype="image/svg+xml"
                data-shape="html_builder/devices/iphone_front_portrait"
                data-mimetype-before-conversion="image/webp"
                class="first"
            >
        </div>
        <div class="test-options-target">
            <img src='${dummyBase64Img}'
                data-attachment-id="1" data-original-id="1"
                data-original-src="/website/static/src/img/snippets_demo/s_text_image.webp"
                data-mimetype="image/svg+xml"
                data-shape="html_builder/devices/iphone_front_portrait"
                data-mimetype-before-conversion="image/webp"
                data-format-mimetype="image/webp"
                class="second"
            >
        </div>
        <div class="test-options-target">
            <img src='${dummyBase64Img}'
                data-attachment-id="1" data-original-id="1"
                data-original-src="/website/static/src/img/snippets_demo/s_text_image.webp"
                data-mimetype="image/svg+xml"
                data-shape="html_builder/devices/iphone_front_portrait"
                class="third"
            >
        </div>
    `);
        await contains(":iframe .test-options-target img.first").click();
        await waitSidebarUpdated();
        expect(`[data-action-id="setImageQuality"]`).toBeVisible();
        await contains(":iframe .test-options-target img.second").click();
        await waitSidebarUpdated();
        expect(`[data-action-id="setImageQuality"]`).toBeVisible();
        await contains(":iframe .test-options-target img.third").click();
        await waitSidebarUpdated();
        expect(`[data-action-id="setImageQuality"]`).toBeVisible();
    });
});

test("Save image with correct parameter", async () => {
    const originalId = 1;
    onRpc(`/html_editor/modify_image/${originalId}`, async (request) => {
        const { params } = await request.json();
        expect(params.res_id).toBe(setupWebsiteBuilderOeId);
        expect(params.res_model).toBe("ir.ui.view");
        expect.step("modify_image");
        // The controller returns image URLs keyed by size.
        return {
            original: "/web/static/img/logo.png?access_token=1234",
        };
    });
    onRpc("ir.ui.view", "save", ({ args }) => true);
    await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img src='${dummyBase64Img}'
                data-original-id="${originalId}"
                data-original-src="/website/static/src/img/snippets_demo/s_text_image.jpg"
                data-mimetype-before-conversion="image/jpeg"
                class="o_modified_image_to_save"
            >
        </div>`);
    await contains(".o-snippets-top-actions button:contains(Save)").click();
    await expect.waitForSteps(["modify_image"]);
    await waitForNone(".o-snippets-top-actions");
});

test("Correct options appear when clicking on a gif image", async () => {
    await clickOnImgAndCheckOptions(testGifImg);
});

test("Correct options appear when clicking on a svg image", async () => {
    await clickOnImgAndCheckOptions(testSvgImg);
});

async function clickOnImgAndCheckOptions(imgEl) {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${imgEl}
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    // Check that the options that need a canvas to work are not displayed
    expect("[data-action-id='cropImage']").not.toHaveCount();
    expect("[data-action-id='setImageFormat']").not.toHaveCount();
    expect("[data-action-id='setImageQuality']").not.toHaveCount();
}
