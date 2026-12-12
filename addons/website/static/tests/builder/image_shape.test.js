import { click, describe, expect, queryOne, test } from "@odoo/hoot";
import { queryFirst, advanceTime, animationFrame, setInputRange } from "@odoo/hoot-dom";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { Plugin } from "@html_editor/plugin";
import {
    addPlugin,
    defineWebsiteModels,
    setupWebsiteBuilder,
    setupWebsiteBuilderWithSnippet,
} from "./website_helpers";
import { onRpcImg, testImg, testSvgImg, testSvgImgSrc } from "./image_test_helpers";
import { dummyCORSSrc, setupCORSProtectedImg } from "@html_builder/../tests/helpers";

defineWebsiteModels();

const selectImageShape = async (shape) => {
    await contains("[data-label='Media'] ~ [data-label='Shape'] button.o_hb_btn").click();
    // Wait for the panel to be opened
    await advanceTime(200);
    await animationFrame();
    await contains(`[data-action-value='${shape}']`).click();
    // Wait for the panel to be closed
    await advanceTime(200);
    await animationFrame();
};

test("Should set a shape on an image", async () => {
    const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    const editor = getEditor();
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric/geo_shuriken");
    // ensure the shape action has been applied
    await editor.shared.operation.next(() => {});

    const img = queryFirst(":iframe .test-options-target img");
    expect(":iframe .test-options-target img").toHaveAttribute("data-attachment-id", "1");
    expect(":iframe .test-options-target img").toHaveAttribute("data-original-id", "1");
    expect(":iframe .test-options-target img").toHaveAttribute("data-mimetype", "image/svg+xml");
    expect(img.src.startsWith("data:image/svg+xml;base64,")).toBe(true);
    expect(":iframe .test-options-target img").toHaveAttribute(
        "data-original-src",
        "/website/static/src/img/snippets_demo/s_text_image.webp"
    );
    expect(":iframe .test-options-target img").toHaveAttribute(
        "data-mimetype-before-conversion",
        "image/webp"
    );
    expect(":iframe .test-options-target img").toHaveAttribute(
        "data-shape",
        "html_builder/geometric/geo_shuriken"
    );
    expect(":iframe .test-options-target img").toHaveAttribute(
        "data-file-name",
        "s_text_image.svg"
    );
});

test("Should remove all shape related dataset items when removing the shape", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric/geo_shuriken");
    await waitSidebarUpdated();

    await contains(
        "[data-label='Shape'] button[data-action-id='setImageShape'] i[data-icon='close_small']"
    ).click();
    await waitSidebarUpdated();

    expect(":iframe .test-options-target img").not.toHaveAttribute("data-shape");
    expect(":iframe .test-options-target img").not.toHaveAttribute("data-file-name");
    expect(":iframe .test-options-target img").not.toHaveAttribute("data-shape-colors");
    expect(":iframe .test-options-target img").not.toHaveAttribute("aspect-ratio");
});

test("Should remove shape from an image with an image_shape src and no data-original-src", async () => {
    onRpcImg("/html_builder/static/image_shapes/composite/composite_double_pill.svg");
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img class="img img-fluid"
                data-shape="html_builder/composite/composite_double_pill"
                data-file-name="s_shape_image_default_image.jpg"
                data-format-mimetype="image/jpeg"
                src="/html_editor/image_shape/website.landscape_md_1/html_builder/composite/composite_double_pill.svg"
                alt=""/>
        </div>
    `);
    onRpc("/html_editor/get_image_info", async (request) => {
        const { params } = await request.json();
        expect.step(params.src);
        return {
            attachment: { id: 1 },
            original: {
                id: 1,
                image_src: "/website/static/src/img/snippets_demo/s_text_image.webp",
                mimetype: "image/webp",
            },
        };
    });
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute(
        "data-shape",
        "html_builder/composite/composite_double_pill"
    );

    await contains(
        "[data-label='Shape'] button[data-action-id='setImageShape'] i[data-icon='close_small']"
    ).click();
    await waitSidebarUpdated();

    expect.verifySteps(["/web/image/website.landscape_md_1"]);
    expect(":iframe .test-options-target img").not.toHaveAttribute("data-shape");
    expect(":iframe .test-options-target img").toHaveAttribute(
        "data-original-src",
        "/website/static/src/img/snippets_demo/s_text_image.webp"
    );
});

test("Changing the shape, from the one that has an animation speed to the one that doesn't, removes the speed attribute", async () => {
    onRpcImg("/html_builder/static/image_shapes/composition/composition_line_2.svg");
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);

    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/composition/composition_line_2");
    await waitSidebarUpdated();

    await setInputRange("[data-action-id='setImageShapeSpeed'] input", 1.2);
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute("data-shape-animation-speed", "1.2");

    await selectImageShape("html_builder/geometric/geo_shuriken");
    await waitSidebarUpdated();

    expect(":iframe .test-options-target img").not.toHaveAttribute("data-shape-animation-speed");
});

test("Changing the shape from the one that has a transform option to the one that doesn't removes the flip and rotate attributes", async () => {
    onRpcImg("/html_builder/static/image_shapes/geometric/geo_triangle.svg");
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);

    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric/geo_triangle");
    await waitSidebarUpdated();

    await contains(`[data-action-id='flipImageShape'][title='Horizontal flip']`).click();
    await waitSidebarUpdated();
    await contains(`[data-action-id='rotateImageShape'][title="Rotate left"]`).click();
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute("data-shape-flip", "x");
    expect(":iframe .test-options-target img").toHaveAttribute("data-shape-rotate", "270");

    await selectImageShape("html_builder/geometric/geo_shuriken");
    await waitSidebarUpdated();

    expect(":iframe .test-options-target img").not.toHaveAttribute("data-shape-flip");
    expect(":iframe .test-options-target img").not.toHaveAttribute("data-shape-rotate");
});

test("Should clean previously saved useless attributes when saving", async () => {
    const imgEl = `
        <img src='/web/image/website.s_text_image_default_image'
            data-attachment-id="1" data-original-id="1"
            data-original-src="/website/static/src/img/snippets_demo/s_text_image.webp"
            data-mimetype-before-conversion="image/webp"
            data-file-name="s_text_image.svg"
            data-shape-colors=";;;;"
            data-shape-flip="x"
            >
        `;
    await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${imgEl}
        </div>
    `);
    onRpc("ir.ui.view", "save", () => {
        expect(":iframe .test-options-target").toHaveInnerHTML(
            `<img src="/web/image/website.s_text_image_default_image"
                data-attachment-id="1" data-original-id="1"
                data-original-src="/website/static/src/img/snippets_demo/s_text_image.webp"
                data-mimetype-before-conversion="image/webp">`
        );
        expect.step("save");
        return true;
    });
    queryOne(":iframe .test-options-target").classList.add("o_dirty");
    await contains(".btn[data-action='save']").click();
    expect.verifySteps(["save"]);
});

test("Should clean shape/hover related data on an incompatible image when saving", async () => {
    await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img src="${dummyCORSSrc}"
                data-shape="html_builder/geometric/geo_shuriken"
                data-file-name="website.svg"
                data-shape-colors=";;;;"
                data-shape-flip="x"
                data-hover-effect="overlay">
        </div>
    `);
    setupCORSProtectedImg();
    onRpc("ir.ui.view", "save", () => {
        expect(":iframe .test-options-target").toHaveInnerHTML(`<img src="${dummyCORSSrc}"/>`);
        expect.step("save");
        return true;
    });
    queryOne(":iframe .test-options-target").classList.add("o_dirty");
    await contains(".btn[data-action='save']").click();
    expect.verifySteps(["save"]);
});

test("Should set a shape on a GIF", async () => {
    // Define the img tag using the specified GIF path.
    const testGif = `<img
        src="/web/image/456-test/test.gif"
        class="img-fluid o_we_custom_image"
    >`;

    // Set up the website builder with the test GIF.
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testGif}
        </div>
        `);

    // Click the GIF to activate the image options in the sidebar.
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    // Select and apply a shape.
    await selectImageShape("html_builder/geometric/geo_shuriken");
    // Wait for the editor to process the change.
    await waitSidebarUpdated();

    const gif = queryFirst(":iframe .test-options-target img");

    // ## Assertions: Verify the shape was applied correctly.

    // 1. The image source should now be an SVG mask, not the original GIF path.
    expect(gif.src.startsWith("data:image/svg+xml;base64,")).toBe(true);

    // 2. The new MIME type for the element is 'image/svg+xml'.
    expect(":iframe .test-options-target img").toHaveAttribute("data-mimetype", "image/svg+xml");

    // 3. The system correctly remembers the original source was a GIF.
    expect(":iframe .test-options-target img").toHaveAttribute(
        "data-mimetype-before-conversion",
        "image/gif"
    );

    // 4. The original source path is preserved in 'data-original-src'.
    expect(":iframe .test-options-target img").toHaveAttribute(
        "data-original-src",
        "/website/static/src/img/snippets_options/header_effect_fade_out.gif"
    );

    // 5. The shape data attribute is correctly set.
    expect(":iframe .test-options-target img").toHaveAttribute(
        "data-shape",
        "html_builder/geometric/geo_shuriken"
    );

    // 6. The stretch option should not be visible as it works with a canvas
    // transformation that is not compatible with a gif.
    expect("[data-action-id='toggleImageShapeRatio']").not.toHaveCount();
});

test("Should change the shape color of an image", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div class="test-options-target">
            ${testImg}
        </div>`,
        {
            loadIframeBundles: true,
        }
    );
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/pattern/pattern_wave_4");
    await waitSidebarUpdated();

    expect(`[data-label="Colors"] .o_we_color_preview`).toHaveCount(4);

    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(1)`).toHaveAttribute(
        "style",
        `background-color: rgb(113, 75, 103);`
    );
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(2)`).toHaveAttribute(
        "style",
        `background-color: rgb(240, 205, 168);`
    );
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(3)`).toHaveAttribute(
        "style",
        `background-color: rgb(246, 245, 244);`
    );
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(4)`).toHaveAttribute(
        "style",
        `background-color: rgb(27, 19, 25);`
    );

    expect(`:iframe .test-options-target img`).toHaveAttribute(
        "data-shape",
        "html_builder/pattern/pattern_wave_4"
    );
    expect(`:iframe .test-options-target img`).toHaveAttribute(
        "data-shape-colors",
        "o-color-1;o-color-2;o-color-3;;o-color-5"
    );

    await contains(`[data-label="Colors"] .o_we_color_preview:nth-child(1)`).click();
    await contains(`.o_font_color_selector [data-color="#FF0000"]`).click();

    await waitSidebarUpdated();

    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(1)`).toHaveAttribute(
        "style",
        `background-color: rgb(255, 0, 0);`
    );
    expect(`:iframe .test-options-target img`).toHaveAttribute(
        "data-shape-colors",
        "#FF0000;o-color-2;o-color-3;;o-color-5"
    );
});
test("Should change the shape color of an image with a class color", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div class="test-options-target">
            ${testImg}
        </div>`,
        {
            loadIframeBundles: true,
        }
    );
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/pattern/pattern_wave_4");
    await waitSidebarUpdated();

    expect(`[data-label="Colors"] .o_we_color_preview`).toHaveCount(4);

    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(1)`).toHaveAttribute(
        "style",
        `background-color: rgb(113, 75, 103);`
    );
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(2)`).toHaveAttribute(
        "style",
        `background-color: rgb(240, 205, 168);`
    );
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(3)`).toHaveAttribute(
        "style",
        `background-color: rgb(246, 245, 244);`
    );
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(4)`).toHaveAttribute(
        "style",
        `background-color: rgb(27, 19, 25);`
    );

    expect(`:iframe .test-options-target img`).toHaveAttribute(
        "data-shape",
        "html_builder/pattern/pattern_wave_4"
    );
    expect(`:iframe .test-options-target img`).toHaveAttribute(
        "data-shape-colors",
        "o-color-1;o-color-2;o-color-3;;o-color-5"
    );

    await contains(`[data-label="Colors"] .o_we_color_preview:nth-child(1)`).click();
    await contains(`.o_font_color_selector [data-color="o-color-2"]`).click();

    await waitSidebarUpdated();

    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(1)`).toHaveAttribute(
        "style",
        `background-color: rgb(240, 205, 168);`
    );
    expect(`:iframe .test-options-target img`).toHaveAttribute(
        "data-shape-colors",
        "o-color-2;o-color-2;o-color-3;;o-color-5"
    );
});
test("Should not show transform action on shape that cannot bet transformed", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric/geo_shuriken");
    await waitSidebarUpdated();
    expect(`[data-action-id="flipImageShape"]`).not.toHaveCount();
    expect(`[data-action-id="rotateImageShape"]`).not.toHaveCount();
});
describe("flip shape axis", () => {
    test("Should flip the shape X axis", async () => {
        const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        const editor = getEditor();
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await selectImageShape("html_builder/geometric/geo_tetris");
        await waitSidebarUpdated();

        expect(`:iframe .test-options-target img`).toHaveAttribute(
            "data-shape",
            "html_builder/geometric/geo_tetris"
        );

        await contains(`[data-action-id="flipImageShape"]:has([data-icon="arrow_range"])`).click();
        // ensure the shape action has been applied
        await editor.shared.operation.next(() => {});

        expect(`:iframe .test-options-target img`).toHaveAttribute("data-shape-flip", "x");
    });
    test("Should unflip the shape X axis", async () => {
        const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        const editor = getEditor();
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await selectImageShape("html_builder/geometric/geo_tetris");
        await waitSidebarUpdated();

        expect(`:iframe .test-options-target img`).toHaveAttribute(
            "data-shape",
            "html_builder/geometric/geo_tetris"
        );

        await contains(`[data-action-id="flipImageShape"]:has([data-icon="arrow_range"])`).click();
        await contains(`[data-action-id="flipImageShape"]:has([data-icon="arrow_range"])`).click();
        // ensure the shape action has been applied
        await editor.shared.operation.next(() => {});

        expect(`:iframe .test-options-target img`).not.toHaveAttribute("data-shape-flip");
    });
    test("Should flip the shape Y axis", async () => {
        const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        const editor = getEditor();
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await selectImageShape("html_builder/geometric/geo_tetris");
        await waitSidebarUpdated();

        expect(`:iframe .test-options-target img`).toHaveAttribute(
            "data-shape",
            "html_builder/geometric/geo_tetris"
        );

        await contains(`[data-action-id="flipImageShape"]:has([data-icon="height"])`).click();
        // ensure the shape action has been applied
        await editor.shared.operation.next(() => {});

        expect(`:iframe .test-options-target img`).toHaveAttribute("data-shape-flip", "y");
    });
    test("Should flip the shape XY axis", async () => {
        const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        const editor = getEditor();
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await selectImageShape("html_builder/geometric/geo_tetris");
        await waitSidebarUpdated();

        expect(`:iframe .test-options-target img`).toHaveAttribute(
            "data-shape",
            "html_builder/geometric/geo_tetris"
        );

        await contains(`[data-action-id="flipImageShape"]:has([data-icon="arrow_range"])`).click();
        await contains(`[data-action-id="flipImageShape"]:has([data-icon="height"])`).click();
        // ensure the shape action has been applied
        await editor.shared.operation.next(() => {});

        expect(`:iframe .test-options-target img`).toHaveAttribute("data-shape-flip", "xy");
    });
});
describe("rotate shape", () => {
    test("Should rotate the shape to the left", async () => {
        const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await selectImageShape("html_builder/geometric/geo_tetris");
        // ensure the shape action has been applied
        await waitSidebarUpdated();

        expect(`:iframe .test-options-target img`).toHaveAttribute(
            "data-shape",
            "html_builder/geometric/geo_tetris"
        );

        await contains(`[data-action-id="rotateImageShape"]:has([data-icon="undo"])`).click();
        // ensure the shape action has been applied
        await waitSidebarUpdated();
        expect(`:iframe .test-options-target img`).toHaveAttribute("data-shape-rotate", "270");
    });
    test("Should remove rotate data when there is no rotation", async () => {
        const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        const editor = getEditor();
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await selectImageShape("html_builder/geometric/geo_tetris");
        await waitSidebarUpdated();

        expect(`:iframe .test-options-target img`).toHaveAttribute(
            "data-shape",
            "html_builder/geometric/geo_tetris"
        );

        await contains(`[data-action-id="rotateImageShape"]:has([data-icon="undo"])`).click();
        await contains(`[data-action-id="rotateImageShape"]:has([data-icon="redo"])`).click();
        // ensure the shape action has been applied
        await editor.shared.operation.next(() => {});

        expect(`:iframe .test-options-target img`).not.toHaveAttribute("data-shape-rotate");
    });
    test("Should rotate the shape to the right", async () => {
        const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        const editor = getEditor();
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await selectImageShape("html_builder/geometric/geo_tetris");
        // ensure the shape action has been applied
        await waitSidebarUpdated();

        expect(`:iframe .test-options-target img`).toHaveAttribute(
            "data-shape",
            "html_builder/geometric/geo_tetris"
        );

        await contains(`[data-action-id="rotateImageShape"]:has([data-icon="redo"])`).click();
        // ensure the shape action has been applied
        await editor.shared.operation.next(() => {});

        expect(`:iframe .test-options-target img`).toHaveAttribute("data-shape-rotate", "90");
    });
});
test("Should not show animate speed if the shape is not animated", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric/geo_tetris");
    await waitSidebarUpdated();
    expect(`[data-action-id="setImageShapeSpeed"]`).not.toHaveCount();
});
test("Should change the speed of an animated shape", async () => {
    const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    const editor = getEditor();
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/pattern/pattern_wave_4");
    // ensure the shape action has been applied
    await waitSidebarUpdated();

    // Default speed is 0 when an animated shape is first applied.
    expect(`:iframe .test-options-target img`).toHaveAttribute("data-shape-animation-speed", "0");
    const originalSrc = queryFirst(":iframe .test-options-target img").src;

    await setInputRange(`[data-action-id="setImageShapeSpeed"] input`, 2);

    // ensure the shape action has been applied
    await editor.shared.operation.next(() => {});

    expect(`:iframe .test-options-target img`).toHaveAttribute("data-shape-animation-speed", "2");
    expect(`:iframe .test-options-target img`).not.toHaveAttribute("src", originalSrc);
    expect(`[data-action-id="setImageShapeSpeed"] input[type="number"]`).toHaveValue(3);
    await setInputRange(`[data-action-id="setImageShapeSpeed"] input`, -2);
    expect(`[data-action-id="setImageShapeSpeed"] input[type="number"]`).toHaveValue(0.33);
});
describe("toggle ratio", () => {
    test("Should not be able to toggle the ratio of a pattern_wave_4", async () => {
        const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await selectImageShape("html_builder/pattern/pattern_wave_4");
        await waitSidebarUpdated();

        expect(`[data-action-id="toggleImageShapeRatio"]`).not.toHaveCount();
    });
    test("A shape with togglable ratio should be added cropped and crop when clicked", async () => {
        const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await selectImageShape("html_builder/geometric/geo_shuriken");
        // ensure the shape action has been applied
        await waitSidebarUpdated();
        const croppedSrc = queryFirst(":iframe .test-options-target img").src;

        await contains(`[data-action-id="toggleImageShapeRatio"] input`).click();
        await waitSidebarUpdated();
        expect(`:iframe .test-options-target img`).not.toHaveAttribute("src", croppedSrc);
    });
});

test("Should reset crop when removing shape with ratio", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);

    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric/geo_shuriken");
    await waitSidebarUpdated();
    expect(`:iframe .test-options-target img`).toHaveAttribute("data-aspect-ratio", "1/1");
    // Remove the shape.
    await contains("[data-action-id='setImageShape']").click();
    await waitSidebarUpdated();
    expect(`:iframe .test-options-target img`).not.toHaveAttribute("data-aspect-ratio");
});

test("Should set the correct aspect ratio to the pill shape", async () => {
    onRpcImg("/html_builder/static/image_shapes/geometric_round/geo_round_pill.svg");

    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);

    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric_round/geo_round_pill");
    await waitSidebarUpdated();

    expect(":iframe .test-options-target img").toHaveAttribute("data-aspect-ratio", "1/2");

    const stretchCheckbox = queryFirst(
        "[data-action-id='toggleImageShapeRatio'] input[type='checkbox']"
    );
    expect(stretchCheckbox).not.toBeChecked();
    await contains(stretchCheckbox).click();
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute("data-aspect-ratio", "0/0");
});

test("Should not keep the aspect ratio when changing shape", async () => {
    onRpcImg("/html_builder/static/image_shapes/geometric_round/geo_round_pill.svg");
    onRpcImg("/html_builder/static/image_shapes/panel/panel_trio_in_r.svg");
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);

    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric_round/geo_round_pill");
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute("data-aspect-ratio", "1/2");

    await selectImageShape("html_builder/geometric/geo_shuriken");
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute("data-aspect-ratio", "1/1");

    await selectImageShape("html_builder/panel/panel_trio_in_r");
    await waitSidebarUpdated();
    // Aspect ratio should be removed when changing to a shape which has not
    // togglable ratio if the current shape has togglable ratio and the default
    // aspect ratio is applied
    expect(":iframe .test-options-target img").not.toHaveAttribute("data-aspect-ratio");

    await selectImageShape("html_builder/geometric/geo_shuriken");
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute("data-aspect-ratio", "1/1");

    const stretchCheckbox = queryFirst(
        "[data-action-id='toggleImageShapeRatio'] input[type='checkbox']"
    );
    expect(stretchCheckbox).not.toBeChecked();
    await contains(stretchCheckbox).click();
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute("data-aspect-ratio", "0/0");

    await selectImageShape("html_builder/panel/panel_trio_in_r");
    await waitSidebarUpdated();
    // Since the default aspect ratio was not applied, the aspect ratio should
    // stay unchanged.
    expect(":iframe .test-options-target img").toHaveAttribute("data-aspect-ratio", "0/0");
});

test("Should set default aspect ratio when changing image", async () => {
    onRpcImg("/html_builder/static/image_shapes/geometric_round/geo_round_pill.svg");
    onRpc("ir.attachment", "search_read", () => [
        {
            name: "landscape_md_9.webp",
            mimetype: "image/webp",
            public: true,
            access_token: false,
            image_src: "/web/image/website.landscape_md_9",
        },
    ]);
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);

    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric_round/geo_round_pill");
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute("data-aspect-ratio", "1/2");

    await contains("button[data-action-id='replaceMedia']").click();
    // We use "click" instead of contains.click because contains wait for the image to be visible.
    // In this test we don't want to wait ~800ms for the image to be visible but we can still click on it
    await click(".o_existing_attachment_cell .o_button_area");
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute("data-aspect-ratio", "1/2");
});

test("Should have the correct active shape in the image shape selector", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);

    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric/geo_tetris");
    await waitSidebarUpdated();

    // Open the image shape selector
    await contains("[data-label='Media'] ~ [data-label='Shape'] button.o_hb_btn").click();
    await waitSidebarUpdated();
    expect("[data-action-value='html_builder/geometric/geo_tetris']").toHaveClass("active");
});

test("Should keep colors when changing speed and vice versa", async () => {
    const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div class="test-options-target">
            ${testImg}
        </div>`,
        {
            loadIframeBundles: true,
        }
    );
    const editor = getEditor();

    // Select image and apply shape
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/pattern/pattern_wave_4");
    await waitSidebarUpdated();

    const imgSelector = ":iframe .test-options-target img";
    const initialColors = [
        queryFirst(`[data-label="Colors"] .o_we_color_preview:nth-child(1)`).style.backgroundColor,
        queryFirst(`[data-label="Colors"] .o_we_color_preview:nth-child(2)`).style.backgroundColor,
        queryFirst(`[data-label="Colors"] .o_we_color_preview:nth-child(3)`).style.backgroundColor,
        queryFirst(`[data-label="Colors"] .o_we_color_preview:nth-child(4)`).style.backgroundColor,
    ];

    // Change speed
    await setInputRange(`[data-action-id="setImageShapeSpeed"] input`, -1);
    await editor.shared.operation.next(() => {});

    // Change first color and verify speed unchanged
    await contains(`[data-label="Colors"] .o_we_color_preview:nth-child(1)`).click();
    await contains(`.o_font_color_selector [data-color="#FF0000"]`).click();
    await waitSidebarUpdated();

    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(1)`).toHaveStyle({
        backgroundColor: "rgb(255, 0, 0)",
    });
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(2)`).toHaveStyle({
        backgroundColor: initialColors[1],
    });
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(3)`).toHaveStyle({
        backgroundColor: initialColors[2],
    });
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(4)`).toHaveStyle({
        backgroundColor: initialColors[3],
    });

    expect(imgSelector).toHaveAttribute("data-shape-animation-speed", "-1");

    // Change speed and verify colors unchanged
    await setInputRange(`[data-action-id="setImageShapeSpeed"] input`, 2);
    await editor.shared.operation.next(() => {});

    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(1)`).toHaveStyle({
        backgroundColor: "rgb(255, 0, 0)",
    });
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(2)`).toHaveStyle({
        backgroundColor: initialColors[1],
    });
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(3)`).toHaveStyle({
        backgroundColor: initialColors[2],
    });
    expect(`[data-label="Colors"] .o_we_color_preview:nth-child(4)`).toHaveStyle({
        backgroundColor: initialColors[3],
    });

    expect(imgSelector).toHaveAttribute("data-shape-animation-speed", "2");
});

test("Be able to add and remove shape from custom groups", async () => {
    class CustomImageShapeGroupsPlugin extends Plugin {
        static id = "customImageShapeGroups";
        resources = {
            image_shape_groups_providers: (shapeGroups) => {
                const geometrics = shapeGroups.basic.subgroups.geometrics.shapes;
                const customShapes = {
                    "html_builder/geometric/geo_shuriken": {
                        ...geometrics["html_builder/geometric/geo_shuriken"],
                        selectLabel: "Custom Shuriken",
                    },
                    "html_builder/geometric/geo_diamond": {
                        ...geometrics["html_builder/geometric/geo_diamond"],
                        selectLabel: "Custom Diamond",
                    },
                };
                const extraShapes = {
                    "html_builder/geometric/geo_triangle": {
                        ...geometrics["html_builder/geometric/geo_triangle"],
                        selectLabel: "Extra Triangle",
                    },
                };
                delete geometrics["html_builder/geometric/geo_shuriken"];
                delete geometrics["html_builder/geometric/geo_diamond"];
                return {
                    basic: {
                        subgroups: {
                            custom: {
                                label: "Custom",
                                shapes: customShapes,
                            },
                        },
                    },
                    extra: {
                        label: "Extra",
                        subgroups: {
                            extra: {
                                label: "Extra",
                                shapes: extraShapes,
                            },
                        },
                    },
                };
            },
        };
    }
    addPlugin(CustomImageShapeGroupsPlugin);

    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    await contains("[data-label='Media'] ~ [data-label='Shape'] button.o_hb_btn").click();
    expect(".o_pager_container").toHaveText(/Custom/);
    expect("button.o_hb_select_pager_tab[data-group-id='extra']").toHaveCount(1);
    expect("[data-action-value='html_builder/geometric/geo_shuriken']").toHaveCount(1);
    expect("[data-action-value='html_builder/geometric/geo_diamond']").toHaveCount(1);
    await contains("[data-action-value='html_builder/geometric/geo_shuriken']").click();
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveAttribute(
        "data-shape",
        "html_builder/geometric/geo_shuriken"
    );
    expect(
        "[data-label='Media'] ~ [data-label='Shape'] button.o_hb_btn:not([data-action-id])"
    ).toHaveText("Custom Shuriken");
});

test("Should reset shape transformation with reset button and when switching shape", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img src='/web/image/website.landscape_md_9'
                data-original-id="1"
                data-original-src="/website/static/src/img/snippets_demo/s_text_image.webp"
                data-mimetype-before-conversion="image/webp"
                data-shape="html_builder/geometric/geo_tetris"
                data-shape-colors=";;;;"
                data-shape-flip="xy"
                data-shape-rotate="270"
            >
        </div>
    `);
    const imgSelector = ":iframe .test-options-target img";

    await contains(imgSelector).click();
    await waitSidebarUpdated();

    await contains("[data-action-id='resetImageShapeTransformation']").click();
    await waitSidebarUpdated();

    expect(imgSelector).toHaveAttribute("data-shape", "html_builder/geometric/geo_tetris");
    expect(imgSelector).not.toHaveAttribute("data-shape-flip");
    expect(imgSelector).not.toHaveAttribute("data-shape-rotate");

    await contains(`[data-action-id="flipImageShape"]:has([data-icon="arrow_range"])`).click();
    await contains(`[data-action-id="rotateImageShape"]:has([data-icon="redo"])`).click();
    await waitSidebarUpdated();

    expect(imgSelector).toHaveAttribute("data-shape-flip", "x");
    expect(imgSelector).toHaveAttribute("data-shape-rotate", "90");

    await contains("[data-label='Media'] ~ [data-label='Shape'] button.o_hb_btn").click();
    await contains("[data-action-value='html_builder/geometric/geo_shuriken']").click();
    await waitSidebarUpdated();

    expect(imgSelector).toHaveAttribute("data-shape", "html_builder/geometric/geo_shuriken");
    expect(imgSelector).not.toHaveAttribute("data-shape-flip");
    expect(imgSelector).not.toHaveAttribute("data-shape-rotate");
});

test("Don't display the shape option on image that do not have an original src", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img src="${dummyCORSSrc}">
        </div>
    `);
    setupCORSProtectedImg();

    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    expect("[data-label='Shape']").toHaveCount(0);
});

test("Check that the stretch option does not appear when applying a shape on a svg image", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div class="test-options-target">
            ${testSvgImg}
        </div>`,
        {
            loadIframeBundles: true,
        }
    );

    // Select image and apply shape
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric/geo_shuriken");
    await waitSidebarUpdated();
    // The stretch option should not be visible as it works with a canvas
    // transformation that is not compatible with a svg.
    expect("[data-action-id='toggleImageShapeRatio']").not.toHaveCount();
});

test("Replacing a shaped image by an svg should also apply the shape on the svg", async () => {
    onRpc("ir.attachment", "search_read", () => [
        {
            id: 1,
            name: "logo",
            mimetype: "image/svg+xml",
            image_src: testSvgImgSrc,
            access_token: false,
            public: true,
        },
    ]);
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div class="test-options-target">
            ${testImg}
        </div>`
    );
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await selectImageShape("html_builder/geometric/geo_shuriken");
    await waitSidebarUpdated();

    await contains("[data-action-id=replaceMedia]").click();
    await contains(".o_we_existing_attachments .o_button_area").click();
    await waitSidebarUpdated();
    const imgEl = queryFirst(":iframe .test-options-target img");
    expect(imgEl.src.startsWith("data:image/svg+xml;base64,")).toBe(true);
    expect(`:iframe .test-options-target img`).toHaveAttribute(
        "data-shape",
        "html_builder/geometric/geo_shuriken"
    );
});

test("Shape should not be applied on replaced CORS-protected image", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<div class="test-options-target">
            <img src='${testSvgImgSrc}' data-mimetype="image/svg+xml" data-shape="html_builder/geometric/geo_shuriken" data-original-id="1665" data-original-src="/website/static/src/img/snippets_demo/s_text_image.webp" data-mimetype-before-conversion="image/jpeg" data-shape-colors=";;;;" data-aspect-ratio="1/1" data-file-name="s_text_image.svg" data-attachment-id="1665">
        </div>`
    );
    setupCORSProtectedImg();
    onRpc("ir.attachment", "search_read", () => [
        {
            id: 1,
            name: "logo",
            mimetype: "image/jpeg",
            image_src: dummyCORSSrc,
            access_token: false,
            public: true,
        },
    ]);
    await contains(":iframe img").click();
    await waitSidebarUpdated();
    await contains("[data-action-id=replaceMedia]").click();
    await contains(".o_we_existing_attachments .o_button_area").click();
    await waitSidebarUpdated();
    const imgEl = queryFirst(":iframe .test-options-target img");
    expect(imgEl).toHaveAttribute("src", dummyCORSSrc);
    expect(imgEl).not.toHaveAttribute("data-shape");
    expect(imgEl).not.toHaveAttribute("data-shape-colors");
});

test("Verify that the image shape color option appears in the sidebar for s_cta_mockups", async () => {
    await setupWebsiteBuilderWithSnippet("s_cta_mockups", {
        loadIframeBundles: true,
    });
    await contains(":iframe .s_cta_mockups .o_grid_item_image img").click();
    expect(`[data-label="Colors"] .o_we_color_preview`).toHaveCount(1);
});
