import { BackgroundOption } from "@html_builder/plugins/background_option/background_option";
import { addBuilderOption, dummyBase64Img } from "@html_builder/../tests/helpers";
import { Plugin } from "@html_editor/plugin";
import { t } from "@odoo/owl";
import {
    advanceTime,
    beforeEach,
    click,
    edit,
    expect,
    mockFetch,
    queryAttribute,
    test,
    waitForNone,
} from "@odoo/hoot";
import { animationFrame, press, queryOne, scroll, waitFor } from "@odoo/hoot-dom";
import { contains, patchWithCleanup } from "@web/../tests/web_test_helpers";
import { PLATFORMS } from "@html_editor/main/media/media_dialog/video_selector";
import { encodeOptionsToParams } from "@html_editor/main/media/video/utils";
import { VIDEO_URLS } from "@html_editor/../tests/_helpers/video";
import {
    addPlugin,
    defineWebsiteModels,
    setupWebsiteBuilder,
    setupWebsiteBuilderWithSnippet,
    toggleMobilePreview,
} from "@website/../tests/builder/website_helpers";
import { patchDragImage } from "@website/../tests/builder/image_test_helpers";

const RGB_RED = "rgb(255, 0, 0)";
const RGB_BLUE = "rgb(0, 0, 255)";
const RGB_GREEN = "rgb(0, 255, 0)";
const HEX_BLUE = "#0000ff";
const HEX_GREEN = "#00ff00";

defineWebsiteModels();
beforeEach(() => patchWithCleanup(PLATFORMS.youtube, { getPosterUrl: () => "/poster.jpg" }));

test("change the background shape of elements", async () => {
    addBuilderOption({
        selector: ".selector",
        applyTo: ".applyTo",
        Component: class TestBackgroundOption extends BackgroundOption {
            static propShape = {
                withColors: t.boolean().optional(true),
                withImages: t.boolean().optional(true),
                // todo: handle with_videos
                withShapes: t.boolean().optional(true),
                withColorCombinations: t.boolean().optional(false),
            };
        },
    });
    await setupWebsiteBuilder(`
        <div class="selector">
            <div id="first" class="applyTo" data-oe-shape-data='{"shape":"html_builder/Connections/01","flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0"}'>
                <div class="o_we_shape o_html_builder_Connections_01"></div>
                AAAA
            </div>
            <div id="second" class="applyTo" data-oe-shape-data='{"shape":"html_builder/Connections/01","flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0"}'>
                <div class="o_we_shape o_html_builder_Connections_01"></div>
                BBBB
            </div>
        </div>`);
    await contains(":iframe .selector").click();
    await contains("div[data-label='Shape'] button.o_hb_btn").click();
    expect(
        ".o_pager_container .o_hb_bg_shape_btn:nth-child(1) .btn.active[data-action-id='setBackgroundShape']"
    ).toHaveCount();
    await contains(
        ".o_pager_container .o_hb_bg_shape_btn:nth-child(2) .btn:not(.active)[data-action-id='setBackgroundShape']"
    ).click();
    expect(":iframe .selector div#first").toHaveAttribute(
        "data-oe-shape-data",
        '{"shape":"html_builder/Connections/02","flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0","selectedColor":true}'
    );
    expect(":iframe .selector div#second").toHaveAttribute(
        "data-oe-shape-data",
        '{"shape":"html_builder/Connections/02","flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0","selectedColor":true}'
    );
});

test("remove background shape", async () => {
    await setupWebsiteBuilder(`
        <section data-oe-shape-data='{"shape":"html_builder/Connections/01","flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0"}'>
            <div class="o_we_shape o_html_builder_Connections_01"></div>
            AAAA
        </section>`);
    await contains(":iframe section").click();
    await contains("div[data-label='Shape'] button[data-action-id='setBackgroundShape']").click();
    expect(":iframe section").not.toHaveAttribute("data-oe-shape-data");
    expect("div[data-label='Shape'] button[data-action-id='setBackgroundShape']").not.toHaveCount();
});

test("toggle Show/Hide on mobile of the shape background", async () => {
    await setupWebsiteBuilder(`
        <section data-oe-shape-data='{"shape":"html_builder/Connections/01","flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0"}'>
            <div class="o_we_shape o_html_builder_Connections_01">
                AAAA
            </div>
        </section>`);
    await contains(":iframe section").click();
    await contains("button[data-action-id='showOnMobile']").click();
    expect(":iframe section .o_we_shape").toHaveClass("o_shape_show_mobile");
    await contains("button[data-action-id='showOnMobile']").click();
    expect(":iframe section .o_we_shape").not.toHaveClass("o_shape_show_mobile");
});

test("Check if an element with a background image has necessary classes", async () => {
    await setupWebsiteBuilder(`
        <section class="s_banner overflow-hidden" style="background-color:(0, 0, 0, 0);
                background-image: url(&quot;/website_slides/static/src/img/banner_default.svg&quot;); height: 300px" data-snippet="s_banner">
            AAA
        </section>`);
    await contains(":iframe section").click();
    expect(":iframe section").toHaveClass("oe_img_bg");
    expect(":iframe section").toHaveClass("o_bg_img_center");
    expect(":iframe section").toHaveClass("o_bg_img_origin_border_box");
});

test("Change the background position and apply", async () => {
    await dragAndDropBgImage();
    await contains(".o_we_image_position_overlay .btn-primary").click();
    expect(".o_we_image_position_overlay").toHaveCount(0);
    expect("button[data-icon='undo']").toBeEnabled();
});

test("Change the background position and discard", async () => {
    await dragAndDropBgImage();
    await contains(".o_we_image_position_overlay .btn-danger").click();
    expect(".o_we_image_position_overlay").toHaveCount(0);
    expect("button[data-icon='undo']").not.toBeEnabled();
});

test("Change the background position and click out of the iframe", async () => {
    await dragAndDropBgImage();
    await contains(".o_customize_tab").click();
    expect(".o_we_image_position_overlay").toHaveCount(0);
    expect("button[data-icon='undo']").not.toBeEnabled();
});

test("Change the background position and save with Alt+S", async () => {
    await dragAndDropBgImage();
    await press(["alt", "s"]);
    await waitForNone(".o_we_image_position_overlay");
});

test("Background position overlay layout", async () => {
    expect.assertions(18);

    const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(
        `<section>
            <div class="container">
                <section style="background-image: url('${dummyBase64Img}'); width: 500px; height: 500px">
                </section>
            </div>
        </section>`
    );

    const iframe = getEditor().editable.ownerDocument.defaultView.frameElement;
    const section = queryOne(":iframe .container section");

    const testLayout = async (mobile) => {
        // In mobile preview, the iframe is scaled by the o_mobile_phone class.
        // This mixin creates multiple similar CSS rules with different scales
        // that activate depending on the screen size.
        // The following scale of 0.87 is just one of them. It is here to have
        // a more representative test.
        const iframeContainerScale = mobile ? 0.87 : 1.0;
        if (mobile) {
            const iframeContainer = queryOne(".o_website_preview.o_is_mobile .o_iframe_container");
            iframeContainer.style.transform = `translate(-50%, -50%) scale(${iframeContainerScale})`;
        }
        await openBgPositionOverlay(section, waitSidebarUpdated);

        // The overlay should cover the whole builder viewport.
        const iframeRect = iframe.getBoundingClientRect();
        const bgOverlayRect = queryOne(".o_we_image_position_overlay").getBoundingClientRect();
        expect(bgOverlayRect.left).toBe(0);
        expect(bgOverlayRect.top).toBe(0);
        expect(bgOverlayRect.width).toBe(window.innerWidth);
        expect(bgOverlayRect.height).toBe(window.innerHeight);

        // The content of the overlay should cover the editing element
        const editingElementRect = section.getBoundingClientRect();
        const overlayContentStyle = getComputedStyle(queryOne(".o_we_overlay_content"));
        expect(parseFloat(overlayContentStyle.left)).toBeCloseTo(
            iframeRect.left + editingElementRect.left * iframeContainerScale
        );
        expect(parseFloat(overlayContentStyle.top)).toBeCloseTo(
            iframeRect.top + editingElementRect.top * iframeContainerScale
        );
        expect(parseFloat(overlayContentStyle.width)).toBeCloseTo(
            editingElementRect.width * iframeContainerScale
        );
        expect(parseFloat(overlayContentStyle.height)).toBeCloseTo(
            editingElementRect.height * iframeContainerScale
        );

        // The loading spinner should not be displayed
        expect(":iframe .o_loading_screen").not.toHaveClass("o_we_ui_loading");
    };

    await testLayout(false);
    await toggleMobilePreview();
    await testLayout(true);
});

test("Background position overlay behavior", async () => {
    expect.assertions(8);

    const movement = 50;
    const positionStartDrag = { x: 100, y: 100 };
    const { startDrag, endDrag } = patchDragImage(
        ".o-overlay-container .o_we_overlay_dragger",
        positionStartDrag,
        { x: positionStartDrag.x + movement, y: positionStartDrag.y + movement }
    );

    const drag = async () => {
        const dragActions = await startDrag();
        expect(".o-overlay-container .o_we_image_position_overlay").toHaveClass("o_we_grabbing");
        await endDrag(dragActions);
    };

    const getBgPosPercent = (el) => {
        const positions = getComputedStyle(el).backgroundPosition.split(" ");
        return {
            x: parseFloat(positions[0]),
            y: parseFloat(positions[1]),
        };
    };

    const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(
        `<section>
            <div class="container">
                <section style="background-image: url('${dummyBase64Img}'); width: 500px;">
                </section>
            </div>
        </section>`,
        {
            // Load the CSS related to the Scroll Effect
            loadIframeBundles: true,
        }
    );

    // Force the dimensions of the web client in order to have consistent result
    // values after dragging. The "Fixed" Scroll Effect is applied only when the
    // iframe is wider than 1200px.
    Object.assign(document.querySelector(".o_web_client").style, {
        left: "0px",
        top: "0px",
        width: "2000px",
        height: "900px",
        transform: "none",
    });

    const section = queryOne(":iframe .container section");
    // Make sure we can scroll
    section.style.height = "1000px";

    await openBgPositionOverlay(section, waitSidebarUpdated);

    // Scrolling on the overlay should scroll the iframe
    await scroll(queryOne(".o_we_image_position_overlay"), { y: 50 }, { scrollable: false });
    await animationFrame();
    expect(":iframe body").toHaveProperty("scrollTop", 50);

    // The Scroll Effect should be set to "None"
    expect("[data-label='Scroll Effect'] button").toHaveText("None");
    await openBgPositionOverlay(section, waitSidebarUpdated);
    expect(section).toHaveClass("o_we_image_positioning");

    // Drag and check that the background moves properly
    await drag();
    const sectionRect = section.getBoundingClientRect();
    // Delta X obtained by applying the formula in getDelta of BackgroundPositionOptionPlugin
    const deltaX = sectionRect.width - sectionRect.height;
    expect(getBgPosPercent(section).x).toBeCloseTo(
        // Formula derived from the one in onDragMove of ImagePositionOverlay
        // 50% being the starting position
        50 + (movement / deltaX) * 100,
        {
            message:
                "Background X position should be dragged correctly with Scroll Effect set to None ",
        }
    );

    // Set Scroll Effect to "Fixed"
    await contains("[data-label='Scroll Effect'] button").click();
    await contains("[data-action-value='fixed']").click();
    await openBgPositionOverlay(section, waitSidebarUpdated);
    // The element with the background is not the section when the Scroll Effect is not "None".
    // However the section (i.e. its parent element) needs to have this class set to hide its content.
    expect(section).toHaveClass("o_we_image_positioning");

    // Drag and check that the background moves properly
    await drag();
    const iframe = getEditor().editable.ownerDocument.defaultView.frameElement;
    const iframeRect = iframe.getBoundingClientRect();
    // Delta Y obtained by applying the formula in getDelta of BackgroundPositionOptionPlugin
    const deltaY = iframeRect.height - iframeRect.width;
    expect(getBgPosPercent(queryOne(":iframe .s_parallax_bg")).y).toBeCloseTo(
        // Formula derived from the one in onDragMove of ImagePositionOverlay
        // 50% being the starting position
        50 + (movement / deltaY) * 100,
        {
            message:
                "Background Y position should be dragged correctly with Scroll Effect set to Fixed ",
        }
    );
});

test("Color filter doesn't disappear when video background is set", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <section class="color-target o_background_video" data-snippet="s_banner" data-name="Banner" data-bg-video-src="/test_route">
            <div class="o_bg_video_container" contenteditable="false">
                <div class="o_bg_video_loading d-flex justify-content-center align-items-center text-primary"></div>
            </div>
            <div>First section</div>
            <div class="o_we_bg_filter" style="background-color: rgba(100, 100, 100, 0.5);" />
        </section>
        <section class="gradient-target o_background_video" data-snippet="s_banner" data-name="Banner" data-bg-video-src="/test_route">
            <div class="o_bg_video_container" contenteditable="false">
                <div class="o_bg_video_loading d-flex justify-content-center align-items-center text-primary"></div>
            </div>
            <div>Second section</div>
            <div class="o_we_bg_filter" style="background-image: linear-gradient(135deg, rgba(255, 204, 51, 0.5) 0%, rgba(226, 51, 255, 0.5) 100%)" />
        </section>`);
    expect(":iframe .o_we_bg_filter").toHaveCount(2);

    await contains(":iframe .color-target").click();
    await waitSidebarUpdated();
    expect(":iframe .color-target .o_we_bg_filter").toHaveCount(1);
    expect(":iframe .gradient-target .o_we_bg_filter").toHaveCount(1);

    await contains(":iframe .gradient-target").click();
    await waitSidebarUpdated();
    expect(":iframe .color-target .o_we_bg_filter").toHaveCount(1);
    expect(":iframe .gradient-target .o_we_bg_filter").toHaveCount(1);
});

test("Color filter set with a color class doesn't disappear when video background is set", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <section class="o_background_video" data-snippet="s_text_image" data-name="Text - Image" data-bg-video-src="/test_route">
            <div class="o_bg_video_container" contenteditable="false">
                <div class="o_bg_video_loading d-flex justify-content-center align-items-center text-primary"></div>
            </div>
            <div class="o_we_bg_filter bg-white-50"></div>
            <div class="container"><p>Some text</p></div>
        </section>`);
    await contains(":iframe section").click();
    await waitSidebarUpdated();
    expect(":iframe section > .o_we_bg_filter").toHaveClass("bg-white-50");
});

async function openBgPositionOverlay(editingElement, waitSidebarUpdated) {
    await contains(editingElement).click();
    await waitSidebarUpdated();
    await contains("button[data-action-id='backgroundPositionOverlay']").click();
    await waitFor(".o-overlay-container .o_we_overlay_dragger", { timeout: 2000 });
}

async function dragAndDropBgImage(builderOptions = {}) {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `
        <section style="background-image: url('${dummyBase64Img}'); width: 500px; height:500px">
            <div class="o_we_shape o_html_builder_Connections_01">
                AAAA
            </div>
        </section>`,
        builderOptions
    );
    await openBgPositionOverlay(":iframe section", waitSidebarUpdated);
    const { startDrag, endDrag } = patchDragImage(
        ".o-overlay-container .o_we_overlay_dragger",
        { x: 199, y: 199 },
        { x: 200, y: 200 }
    );
    const dragActions = await startDrag();
    await endDrag(dragActions);
}

test("change the main color of a background image of type '/html_editor/shape'", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `
            <section style="background-image: url('/html_editor/shape/http_routing/404.svg?c2=o-color-2');">
                AAAA
            </section>
        `,
        {
            loadIframeBundles: true,
        }
    );
    await contains(":iframe section").click();
    await waitSidebarUpdated();
    await contains("[data-label='Main Color'] .o_we_color_preview").click();
    await contains(
        ".o-main-components-container .o_colorpicker_section [data-color='o-color-5']"
    ).hover();
    expect(":iframe section").toHaveStyle({
        backgroundImage: `url("${window.location.origin}/html_editor/shape/http_routing/404.svg?c2=o-color-5")`,
    });
    await contains(
        ".o-main-components-container .o_colorpicker_section [data-color='o-color-4']"
    ).hover();
    expect(":iframe section").toHaveStyle({
        backgroundImage: `url("${window.location.origin}/html_editor/shape/http_routing/404.svg?c2=o-color-4")`,
    });
});

test("open the media dialog to toggle the image background but do not choose an image", async () => {
    await setupWebsiteBuilder(`
        <section>
            AAAA
        </section>`);
    await contains(":iframe section").click();
    await contains("[data-action-id='toggleBgImage']").click();
    await contains(".modal button.btn-close").click();
    await contains("[data-action-id='toggleBgImage']").click();
    expect(".modal").toBeDisplayed();
});

test("remove the background image of a snippet", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <section style="background-image: url('${dummyBase64Img}'); width: 500px; height:500px">
            <div class="o_we_shape o_html_builder_Connections_01">
                AAAA
            </div>
        </section>`);
    await contains(":iframe section").click();
    await waitSidebarUpdated();
    expect(":iframe section").toHaveStyle("backgroundImage");
    await contains("[data-action-id='toggleBgImage']").click();
    await waitSidebarUpdated();
    expect(":iframe section").not.toHaveStyle("backgroundImage", { inline: true });
});

test("changing shape's background color doesn't hide the shape itself", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `<section style="background-image: url('/html_editor/shape/http_routing/404.svg?c2=o-color-2');">
            AAAA
        </section>`,
        {
            loadIframeBundles: true,
        }
    );
    await contains(":iframe section").click();
    await contains("div[data-label='Shape'] button.o_hb_btn").click();
    await contains(
        ".o_pager_container .o_hb_bg_shape_btn [data-action-value='html_builder/Connections/01'][data-action-id='setBackgroundShape']"
    ).click();
    await waitSidebarUpdated();
    const backgroundImageValue = getComputedStyle(queryOne(":iframe .o_we_shape")).backgroundImage;
    expect(backgroundImageValue).toMatch(/Connections(\/|%2F)01/);
    await contains("[data-label='Colors'] button:nth-child(2)").click();
    await contains(".o_colorpicker_section button[data-color='o-color-1']").click();
    expect(":iframe .o_we_shape").toHaveStyle({ backgroundImage: backgroundImageValue });
});

test("remove background image removes color filter", async () => {
    await setupWebsiteBuilder(`
        <section>
        <span class="s_parallax_bg_wrap">
            <span class='s_parallax_bg oe_img_bg o_bg_img_center' style="background-image: url('${dummyBase64Img}') !important;">aaa</span>
        </span>
            <div class="o_we_bg_filter bg-black-50"><br></div>
        </section>`);
    await contains(":iframe section").click();
    expect(":iframe section .o_we_bg_filter").toHaveCount(1);
    await contains("[data-action-id='toggleBgImage']").click();
    expect(":iframe section .o_we_bg_filter").not.toHaveCount();
});

test("remove background image removes gradient color filter", async () => {
    await setupWebsiteBuilder(`
        <section style="background-image: url('${dummyBase64Img}');">
            <div class="o_we_bg_filter"
                style="background-image: linear-gradient(135deg, red, blue);"></div>
            AAAA
        </section>`);
    await contains(":iframe section").click();
    await contains("[data-action-id='toggleBgImage']").click();
    expect(":iframe section .o_we_bg_filter").not.toHaveCount();
});

test("change background size", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <section class="o_bg_img_opt_repeat" style="background-image: url('${dummyBase64Img}'); width: 500px; height:500px; background-size: 100px;">
        </section>`);

    const section = await waitFor(":iframe section");
    await contains(section).click();

    await waitSidebarUpdated();

    const widthInput = await waitFor(
        '[data-action-id="setBackgroundSize"][data-action-param="width"] > input'
    );
    const heightInput = await waitFor(
        '[data-action-id="setBackgroundSize"][data-action-param="height"] > input'
    );

    expect(heightInput).toHaveValue(NaN);

    await contains(heightInput).edit("0");
    await animationFrame();
    expect(heightInput).toHaveValue(1, { message: "minimum value is 1" });
    expect(section).toHaveStyle("background-size: 100px 1px, cover", { inline: true });

    await contains(heightInput).edit("");
    expect(heightInput).toHaveValue(NaN);
    expect(section).toHaveStyle({ "background-size": /^100px/ });

    await contains(widthInput).edit("");
    expect(widthInput).toHaveValue(NaN, { message: "height input should stay empty" });
    expect(heightInput).toHaveValue(NaN, { message: "height input should stay empty" });
    expect(section).toHaveStyle("background-size: auto, cover", { inline: true });

    await contains(widthInput).edit("0");
    await animationFrame();
    expect(widthInput).toHaveValue(1, { message: "minimum value is 1" });
    expect(section).toHaveStyle({ "background-size": /^1px/ });
});

test("background shape detection is compatible with previous ones (web_editor)", async () => {
    await setupWebsiteBuilder(`
        <section data-oe-shape-data='{"shape":"web_editor/Connections/01","flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0"}'>
            <div class="o_we_shape o_html_builder_Connections_01"></div>
            AAAA
        </section>`);
    await contains(":iframe section").click();
    expect("div[data-label='Shape'] .btn-group button:first-of-type").toHaveText("Connections 01");
    await contains("div[data-label='Shape'] .btn-group button:first-of-type").click();
    expect("button.active[data-action-id='setBackgroundShape']").toHaveAttribute(
        "data-action-value",
        "html_builder/Connections/01"
    );
});

test("can customize background shape groups", async () => {
    class CustomBackgroundShapeGroupsPlugin extends Plugin {
        static id = "customBackgroundShapeGroups";
        resources = {
            background_shape_groups_providers: (shapeGroups) => {
                const connections = shapeGroups.basic.subgroups.connections.shapes;
                const customShapes = {
                    "html_builder/Connections/01": {
                        ...connections["html_builder/Connections/01"],
                        selectLabel: "Custom 01",
                    },
                    "html_builder/Connections/02": {
                        ...connections["html_builder/Connections/02"],
                        selectLabel: "Custom 02",
                    },
                };
                const extraShapes = {
                    "html_builder/Connections/03": {
                        ...connections["html_builder/Connections/03"],
                        selectLabel: "Extra 03",
                    },
                };
                delete connections["html_builder/Connections/01"];
                delete connections["html_builder/Connections/02"];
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
    addPlugin(CustomBackgroundShapeGroupsPlugin);

    await setupWebsiteBuilder(`<section>AAAA</section>`);
    await contains(":iframe section").click();
    await contains("div[data-label='Shape'] button.o_hb_btn").click();
    expect(".o_pager_container").toHaveText(/Custom/);
    expect("button.o_hb_select_pager_tab[data-group-id='extra']").toHaveCount(1);
    expect("[data-action-value='html_builder/Connections/01']").toHaveCount(1);
    expect("[data-action-value='html_builder/Connections/02']").toHaveCount(1);
    await contains("[data-action-value='html_builder/Connections/01']").click();
    expect(":iframe section").toHaveAttribute(
        "data-oe-shape-data",
        '{"shape":"html_builder/Connections/01","flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0","selectedColor":false}'
    );
    expect("div[data-label='Shape'] button:not([data-action-id])").toHaveText("Custom 01");
});

test("Connections shape updates when neighbor snippet visibility updates", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `
        <main>
            <section id="section1" data-snippet="s_snippet"
                    data-oe-shape-data='{"shape":"html_builder/Connections/01","colors":{"c5":"${RGB_RED}"},"flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0", "selectedColor":false}'>
                <div class="o_we_shape o_html_builder_Connections_01"></div>
                Section 1
            </section>
            <section id="section2" style="background-color: ${RGB_BLUE};" data-snippet="s_snippet">
                Section 2
            </section>
            <section id="section3" style="background-color: ${RGB_GREEN};" data-snippet="s_snippet">
                Section 3
            </section>
        </main>
    `,
        {
            loadIframeBundles: true,
        }
    );
    await contains(":iframe #section2").click();
    await contains(
        "[data-action-id='toggleDeviceVisibility'][data-action-param='no_desktop']"
    ).click();
    await waitSidebarUpdated();
    const shapeData = JSON.parse(queryOne(":iframe #section1").dataset.oeShapeData);
    expect(shapeData.colors.c5).toBe(HEX_GREEN);
});

test("Connections shape do not update when switching background color of neighbor invisible element", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `
        <main>
            <section id="section1" data-snippet="s_snippet"
                    data-oe-shape-data='{"shape":"html_builder/Connections/01","colors":{"c5":"${RGB_BLUE}"},"flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0", "selectedColor":false}'>
                <div class="o_we_shape o_html_builder_Connections_01"></div>
                Section 1
            </section>
            <section id="section2" class="d-lg-none o_snippet_desktop_invisible o_snippet_override_invisible" style="background-color: ${RGB_BLUE};" data-snippet="s_snippet">
                Section 2
            </section>
            <section id="section3" style="background-color: ${RGB_BLUE};" data-snippet="s_snippet">
                Section 3
            </section>
        </main>
    `,
        {
            loadIframeBundles: true,
        }
    );
    await contains(":iframe #section2").click();
    await contains(".o_we_color_preview").click();
    await contains(`[data-color='o_cc4']`).click();
    await waitSidebarUpdated();
    const shapeData = JSON.parse(queryOne(":iframe #section1").dataset.oeShapeData);
    expect(shapeData.colors.c5).toBe(HEX_BLUE);
});

test("Connections shape do not update if it is inside an invisible element", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `
        <main>
            <section id="section1" data-snippet="s_snippet"
                    data-oe-shape-data='{"shape":"html_builder/Connections/01","colors":{"c5":"${RGB_BLUE}"},"flip":[],"showOnMobile":false,"shapeAnimationSpeed":"0", "selectedColor":false}'>
                <div class="o_we_shape o_html_builder_Connections_01"></div>
                Section 1
            </section>
            <section id="section2" style="background-color: ${RGB_BLUE};" data-snippet="s_snippet">
                Section 2
            </section>
            <section id="section3" style="background-color: ${RGB_GREEN};" data-snippet="s_snippet">
                Section 3
            </section>
        </main>
    `,
        {
            loadIframeBundles: true,
        }
    );
    await contains(":iframe #section1").click();
    await contains(".overlay [data-icon='keyboard_arrow_down']").click();
    let shapeData = JSON.parse(queryOne(":iframe #section1").dataset.oeShapeData);
    expect(shapeData.colors.c5).toBe(HEX_GREEN);
    await contains(
        "[data-action-id='toggleDeviceVisibility'][data-action-param='no_desktop']"
    ).click();
    await waitSidebarUpdated();
    await contains(".o_we_invisible_entry").click();
    await contains(".overlay [data-icon='keyboard_arrow_up']").click();
    shapeData = JSON.parse(queryOne(":iframe #section1").dataset.oeShapeData);
    expect(shapeData.colors.c5).toBe(HEX_GREEN);
});

test("Previewed shape has the correct color when no shape is applied", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `
        <section id="section1" data-snippet="s_snippet">
            Section 1
        </section>
        <section id="section2" style="background-color: ${RGB_BLUE};" data-snippet="s_snippet">
            Section 2
        </section>
    `,
        {
            loadIframeBundles: true,
        }
    );
    await contains(":iframe #section1").click();
    await contains("[data-label='Shape'] button").click();
    await waitSidebarUpdated();
    expect(getComputedStyle(queryOne(".o_html_builder_Connections_01")).backgroundImage).toInclude(
        encodeURIComponent(HEX_BLUE)
    );
});

test("Previewed shape has the correct color and flip when a shape is applied", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `
        <section id="section1" style="background-color: ${RGB_BLUE};" data-snippet="s_snippet">
                Section 1
            </section>
        <section id="section2" data-snippet="s_snippet"
                    data-oe-shape-data='{"shape":"html_builder/Connections/01","colors":{"c5":"${RGB_BLUE}"},"flip":["x", "y"],"showOnMobile":false,"shapeAnimationSpeed":"0", "selectedColor":false}'>
                <div class="o_we_shape o_html_builder_Connections_01"></div>
            Section 2
        </section>
    `,
        {
            loadIframeBundles: true,
        }
    );
    await contains(":iframe #section2").click();
    await contains("[data-label='Shape'] button").click();
    await waitSidebarUpdated();
    const shapePreviewStyle = getComputedStyle(
        queryOne(".o_html_builder_Connections_01")
    ).backgroundImage;
    expect(shapePreviewStyle).toInclude(encodeURIComponent(HEX_BLUE));
    expect(shapePreviewStyle).toInclude("flip=xy");
});

test("Change the background position when multiple background layer is applied", async () => {
    await dragAndDropBgImage({ loadIframeBundles: true });
    const section = await waitFor(":iframe section");
    await contains(section).click();
    expect(section).not.toHaveClass("o_bg_img_opt_repeat");
    expect(section).toHaveStyle("background-size: cover");
    await contains("[data-label='Background'] .o_we_color_preview").click();
    await contains(".o_font_color_selector .gradient-tab").click();
    await contains(".o_colorpicker_gradient_section .o_gradient_color_button").click();
    await contains("[data-label='Position'] .dropdown-toggle").click();
    await contains("[data-action-value='repeat-pattern']").click();
    expect(section).toHaveClass("o_bg_img_opt_repeat");
    expect(section).toHaveStyle({ "background-size": /^100px.+cover$/ });
    expect("[data-action-value='repeat-pattern']").toHaveClass("active");
});

for (const [platform, platformClass] of Object.entries(PLATFORMS)) {
    if ("hideControls" in platformClass.optionsConfig) {
        test(`background video applies hideControls & hideFullscreen options to video selector ${platform}`, async () => {
            await setupWebsiteBuilderWithSnippet("s_cover");
            const videoUrl = VIDEO_URLS[platform].base;

            mockFetch(() => '{"data": "mockFetch api result data"}');

            await contains(":iframe .s_cover").click();
            await contains('[data-container-title="Cover"]').click();
            await contains('[data-action-id="toggleBgVideo"]').click();

            await click("#o_video_text");
            await edit(videoUrl);

            await advanceTime(100);

            await contains("div.modal .modal-footer button.btn-primary").click();
            await waitForNone(`div.modal`);

            const videoSrc = queryAttribute(":iframe .o_background_video", "data-bg-video-src");
            // e.g. "controls=0" for YouTube, "hideEmbedTopBar=true&hide_share=true&…" for Loom
            expect(videoSrc).toInclude(
                encodeOptionsToParams({ hideControls: true }, platformClass.optionsConfig)
            );
        });
    }
}

for (const [platform, platformClass] of Object.entries(PLATFORMS)) {
    if ("loop" in platformClass.optionsConfig) {
        test(`background video applies the loop option to video selector ${platform}`, async () => {
            await setupWebsiteBuilderWithSnippet("s_cover");
            const videoUrl = VIDEO_URLS[platform].base;

            mockFetch(() => '{"data": "mockFetch api result data"}');

            await contains(":iframe .s_cover").click();
            await contains('[data-container-title="Cover"]').click();
            await contains('[data-action-id="toggleBgVideo"]').click();

            await click("#o_video_text");
            await edit(videoUrl);

            await advanceTime(100);

            await contains("div.modal .modal-footer button.btn-primary").click();
            await waitForNone(`div.modal`);

            const videoSrc = queryAttribute(":iframe .o_background_video", "data-bg-video-src");
            const loopConfig = platformClass.optionsConfig.loop;
            const enabledValue = loopConfig.type === Boolean ? "true" : "1";
            for (const paramName of loopConfig.params) {
                expect(videoSrc).toMatch(`${paramName}=${enabledValue}`);
            }

            if (platform === "youtube") {
                const videoId = platformClass.isValidVideoUrl(videoUrl).groups.id;
                expect(videoSrc).toMatch(`playlist=${videoId}`);
            }
        });
    }
}

test("background video: the video is applied even if its poster cannot be fetched", async () => {
    patchWithCleanup(PLATFORMS.youtube, { getPosterUrl: () => Promise.reject(new Error()) });
    await setupWebsiteBuilderWithSnippet("s_cover");
    mockFetch(() => '{"data": "mockFetch api result data"}');
    await contains(":iframe .s_cover").click();
    await contains('[data-container-title="Cover"]').click();
    await contains('[data-action-id="toggleBgVideo"]').click();
    await click("#o_video_text");
    await edit(VIDEO_URLS.youtube.base);
    await advanceTime(100);
    await contains("div.modal .modal-footer button.btn-primary").click();
    await waitForNone("div.modal");
    expect(":iframe .s_cover").toHaveClass("o_background_video");
});

test("background video: the poster is saved with the video and removed with it", async () => {
    await setupWebsiteBuilderWithSnippet("s_cover");
    mockFetch(() => '{"data": "mockFetch api result data"}');
    await contains(":iframe .s_cover").click();
    await contains('[data-container-title="Cover"]').click();
    await contains('[data-action-id="toggleBgVideo"]').click();
    await click("#o_video_text");
    await edit(VIDEO_URLS.youtube.base);
    await advanceTime(100);
    await contains("div.modal .modal-footer button.btn-primary").click();
    await waitForNone("div.modal");
    const sectionEl = queryOne(":iframe .s_cover");
    expect(sectionEl.style.getPropertyValue("--o-bg-video-poster")).toBe('url("/poster.jpg")');
    await contains('[data-action-id="removeBgVideo"]').click();
    expect(sectionEl.style.getPropertyValue("--o-bg-video-poster")).toBe("");
});
