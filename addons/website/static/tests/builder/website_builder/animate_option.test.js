import {
    expandToolbar,
    expectAccessibleLabels,
    expectConsistentAriaStates,
} from "@html_editor/../tests/_helpers/toolbar";
import { beforeEach, describe, expect, press, test, waitFor, waitForNone } from "@odoo/hoot";
import { queryFirst, queryOne, setInputRange } from "@odoo/hoot-dom";
import { xml } from "@odoo/owl";
import { contains, onRpc } from "@web/../tests/web_test_helpers";
import { patch } from "@web/core/utils/patch";
import { addBuilderOption } from "@html_builder/../tests/helpers";
import {
    defineWebsiteModels,
    setupWebsiteBuilder,
} from "@website/../tests/builder/website_helpers";
import { Animation } from "@website/interactions/animation";
import { setSelection, thirdClick } from "@html_editor/../tests/_helpers/selection";
import { insertText } from "@html_editor/../tests/_helpers/user_actions";
import { advanceTime } from "@odoo/hoot-mock";

defineWebsiteModels();

const base64Img =
    "data:image/png;base64, iVBORw0KGgoAAAANSUhEUgAAAAUA\n        AAAFCAYAAACNbyblAAAAHElEQVQI12P4//8/w38GIAXDIBKE0DHxgljNBAAO\n            9TXL0Y4OHwAAAABJRU5ErkJggg==";

const testImg = `<img data-attachment-id="1" data-original-id="1" data-mimetype="image/png" src='/base/static/img/logo_white.png'>`;

function getAnimatedImg(animationClasses) {
    return `<img class="o_animate ${animationClasses}" style="height: 100px;" data-attachment-id="1" data-original-id="1" data-mimetype="image/png" src="/base/static/img/logo_white.png">`;
}

const styleContent = `
.o_animate {
    animation-duration: 1s;
    --wanim-intensity: 50;
}
`;

test("visibility of animation animation=none", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    expect(".o_hb_options_container [data-label='Effect']").not.toBeVisible();
    expect(".o_hb_options_container [data-label='Direction']").not.toHaveCount();
    expect(".o_hb_options_container [data-label='Trigger']").not.toBeVisible();
    expect(".o_hb_options_container [data-label='Intensity']").not.toHaveCount();
    expect(".o_hb_options_container [data-label='Start After']").not.toHaveCount();
    expect(".o_hb_options_container [data-label='Duration']").not.toHaveCount();
});
describe("onAppearance", () => {
    test("visibility of animation animation=onAppearance", async () => {
        const { waitSidebarUpdated } = await setupWebsiteBuilder(
            `
                <div class="test-options-target">
                    ${testImg}
                </div>
            `,
            { styleContent, interactions: ["website.animation"] }
        );
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
        await contains(".o-dropdown--menu [data-action-value='onAppearance']").click();
        await waitSidebarUpdated();
        expect(".o_hb_options_container [data-label='Animation'] .o-dropdown").toHaveText(
            "On Appearance"
        );
        expect(":iframe .test-options-target img").toHaveClass("o_animating");

        expect(".o_hb_options_container [data-label='Effect'] .o-dropdown").toHaveText("Fade");
        expect(".o_hb_options_container [data-label='Direction'] .o-dropdown").toHaveText(
            "In place"
        );
        expect(".o_hb_options_container [data-label='Trigger'] .o-dropdown").toHaveText(
            "First Time Only"
        );
        expect(".o_hb_options_container [data-label='Intensity']").not.toHaveCount();
        expect(".o_hb_options_container [data-label='Scroll Zone']").not.toHaveCount();
        expect(".o_hb_options_container [data-label='Start After'] input").toHaveValue(0);
        expect(".o_hb_options_container [data-label='Duration'] input").toHaveValue(1);
    });
    test("visibility of animation animation=onAppearance effect=slide", async () => {
        const { waitSidebarUpdated } = await setupWebsiteBuilder(
            `
                <div class="test-options-target">
                    ${testImg}
                </div>
            `,
            { styleContent }
        );
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
        await contains(".o-dropdown--menu [data-action-value='onAppearance']").click();

        await contains(".o_hb_options_container [data-label='Effect'] .dropdown-toggle").click();
        await contains(".o-dropdown--menu [data-action-value='o_anim_slide_in']").click();
        await waitSidebarUpdated();
        expect(".o_hb_options_container [data-label='Effect'] .o-dropdown").toHaveText("Slide");

        expect(".o_hb_options_container [data-label='Direction'] .o-dropdown").toHaveText(
            "From right"
        );
        expect(".o_hb_options_container [data-label='Trigger'] .o-dropdown").toHaveText(
            "First Time Only"
        );
        expect(".o_hb_options_container [data-label='Intensity'] input").toHaveValue(50);
        expect(".o_hb_options_container [data-label='Scroll Zone']").not.toHaveCount();
        expect(".o_hb_options_container [data-label='Start After'] input").toHaveValue(0);
        expect(".o_hb_options_container [data-label='Duration'] input").toHaveValue(1);
    });
    test("visibility of animation animation=onAppearance effect=bounce", async () => {
        const { waitSidebarUpdated } = await setupWebsiteBuilder(
            `
                <div class="test-options-target">
                    ${testImg}
                </div>
            `,
            { styleContent }
        );
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
        await contains(".o-dropdown--menu [data-action-value='onAppearance']").click();

        await contains(".o_hb_options_container [data-label='Effect'] .dropdown-toggle").click();
        await contains(".o-dropdown--menu [data-action-value='o_anim_bounce_in']").click();
        await waitSidebarUpdated();
        expect(".o_hb_options_container [data-label='Effect'] .o-dropdown").toHaveText("Bounce");

        expect(".o_hb_options_container [data-label='Direction'] .o-dropdown").toHaveText(
            "In place"
        );
        expect(".o_hb_options_container [data-label='Trigger'] .o-dropdown").toHaveText(
            "First Time Only"
        );
        expect(".o_hb_options_container [data-label='Intensity'] input").toHaveValue(50);
        expect(".o_hb_options_container [data-label='Scroll Zone']").not.toHaveCount();
        expect(".o_hb_options_container [data-label='Start After'] input").toHaveValue(0);
        expect(".o_hb_options_container [data-label='Duration'] input").toHaveValue(1);
        await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
        await contains(".o-dropdown--menu [data-action-value='onScroll']").click();
        await waitSidebarUpdated();
        expect(".o_hb_options_container [data-label='Intensity']").toHaveCount(1);
    });
    test("visibility of animation animation=onAppearance effect=flash", async () => {
        const { waitSidebarUpdated } = await setupWebsiteBuilder(
            `
                <div class="test-options-target">
                    ${testImg}
                </div>
            `,
            { styleContent }
        );
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();

        await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
        await contains(".o-dropdown--menu [data-action-value='onAppearance']").click();

        await contains(".o_hb_options_container [data-label='Effect'] .dropdown-toggle").click();
        await contains(".o-dropdown--menu [data-action-value='o_anim_flash']").click();
        await waitSidebarUpdated();
        expect(".o_hb_options_container [data-label='Effect'] .o-dropdown").toHaveText("Flash");

        expect(".o_hb_options_container [data-label='Direction']").not.toHaveCount();
        expect(".o_hb_options_container [data-label='Trigger'] .o-dropdown").toHaveText(
            "First Time Only"
        );
        expect(".o_hb_options_container [data-label='Intensity'] input").toHaveValue(50);
        expect(".o_hb_options_container [data-label='Scroll Zone']").not.toHaveCount();
        expect(".o_hb_options_container [data-label='Start After'] input").toHaveValue(0);
        expect(".o_hb_options_container [data-label='Duration'] input").toHaveValue(1);
    });
});
test("visibility of animation animation=onScroll", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='onScroll']").click();
    await waitSidebarUpdated();
    expect(".o_hb_options_container [data-label='Animation'] .o-dropdown").toHaveText("On Scroll");

    expect(".o_hb_options_container [data-label='Effect'] .o-dropdown").toHaveText("Fade");
    expect(".o_hb_options_container [data-label='Direction'] .o-dropdown").toHaveText("In place");

    expect(".o_hb_options_container [data-label='Trigger']").not.toBeVisible();
    expect(".o_hb_options_container [data-label='Intensity']").not.toHaveCount();
    expect(".o_hb_options_container [data-label='Start After']").not.toHaveCount();
    expect(".o_hb_options_container [data-label='Duration']").not.toHaveCount();

    expect(".o_hb_options_container [data-label='Scroll Zone']").toBeVisible();
});
test("reset to 'Fade' effect on animation=onScroll if current effect is appearance-only", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(
        `
                <div class="test-options-target">
                    ${testImg}
                </div>
            `,
        { styleContent }
    );
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='onAppearance']").click();

    await contains(".o_hb_options_container [data-label='Effect'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='o_anim_flash']").click();
    await waitSidebarUpdated();
    expect(".o_hb_options_container [data-label='Effect'] .o-dropdown").toHaveText("Flash");

    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='onScroll']").click();
    await waitSidebarUpdated();
    expect(".o_hb_options_container [data-label='Animation'] .o-dropdown").toHaveText("On Scroll");

    expect(".o_hb_options_container [data-label='Effect'] .o-dropdown").toHaveText("Fade");
    expect(":iframe .test-options-target img").not.toHaveClass("o_anim_flash");
    expect(":iframe .test-options-target img").toHaveClass("o_anim_fade_in");
});
test("visibility of animation animation=onHover", async () => {
    function expectOnHoverOptions(options) {
        const labels = [
            "Effect",
            "Direction",
            "Trigger",
            "Intensity",
            "Scroll Zone",
            "Start After",
            "Duration",
            "Color",
            "Overlay",
            "Stroke Width",
        ];
        expect(new Set(labels).isSupersetOf(new Set(Object.keys(options)))).toBe(true, {
            message: `keys not in labels: ${[
                ...new Set(Object.keys(options)).difference(new Set(labels)),
            ].join()}`,
        });
        for (const label of labels) {
            const labelSelector = `.o_hb_options_container [data-label='${label}']:visible`;
            if (typeof options[label] === "string") {
                expect(labelSelector + " button").toHaveText(options[label]);
            } else {
                expect(labelSelector).toHaveCount(options[label] ?? 0);
            }
        }
    }

    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();

    // NOTE: we use waitSidebarUpdated because setting the hover effect may
    // take some time (and setting "On Hover" sets a default)

    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='onHover']").click();
    await waitSidebarUpdated();
    expect(".o_hb_options_container [data-label='Animation'] .o-dropdown").toHaveText("On Hover");
    expectOnHoverOptions({ Effect: "Overlay", Color: 1 });

    await contains(".o_hb_options_container [data-label='Effect'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='image_zoom_in']").click();
    await waitSidebarUpdated();
    expectOnHoverOptions({ Effect: "Zoom In", Intensity: 1, Overlay: 1 });

    await contains(".o_hb_options_container [data-label='Effect'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='image_zoom_out']").click();
    await waitSidebarUpdated();
    expectOnHoverOptions({ Effect: "Zoom Out", Intensity: 1, Overlay: 1 });

    await contains(".o_hb_options_container [data-label='Effect'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='dolly_zoom']").click();
    await waitSidebarUpdated();
    expectOnHoverOptions({ Effect: "Dolly Zoom", Intensity: 1, Overlay: 1 });

    await contains(".o_hb_options_container [data-label='Effect'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='outline']").click();
    await waitSidebarUpdated();
    expectOnHoverOptions({ Effect: "Outline", Color: 1, "Stroke Width": 1 });

    await contains(".o_hb_options_container [data-label='Effect'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='image_mirror_blur']").click();
    await waitSidebarUpdated();
    expectOnHoverOptions({ Effect: "Mirror Blur", Intensity: 1 });
});
test("animation=onHover should not be visible when the image is a device shape", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img data-shape="html_builder/devices/iphone_front_portrait" src='${base64Img}'>
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    expect(".o-dropdown--menu [data-action-value='onHover']").not.toHaveCount();
});
test("animation=onHover should not be visible when the image has a wrong mimetype", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img data-attachment-id="1" data-original-id="1" data-mimetype="foo/bar" src='${base64Img}'>
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    expect(".o-dropdown--menu [data-action-value='onHover']").not.toHaveCount();
});
test("animation=onHover should not be visible when the image has a cors protected image", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img data-attachment-id="1" data-original-id="1" src='/web/image/0-redirect/foo.jpg'>
        </div>
    `);
    onRpc(
        "/*",
        (req) => {
            const route = new URL(req.url).pathname;
            switch (route) {
                case "/html_editor/get_image_info":
                    return {
                        error: null,
                        result: {
                            attachment: { id: 1 },
                            original: {
                                id: 1,
                                image_src:
                                    "/website/static/src/img/snippets_demo/s_text_image.webp",
                                mimetype: "image/webp",
                            },
                        },
                    };
                case "/website/static/src/img/snippets_demo/s_text_image.webp":
                    return;
                default:
                    expect.step(route);
                    throw new Error("simulated cors error");
            }
        },
        { pure: true }
    );
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    expect.verifySteps(["/web/image/0-redirect/foo.jpg"]);
    expect(".o-dropdown--menu [data-action-value='onHover']").not.toHaveCount();
});

test("image should not be lazy onAppearance", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    expect(":iframe .test-options-target img").toHaveProperty("loading", "auto");

    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='onAppearance']").click();
    expect(":iframe .test-options-target img").toHaveProperty("loading", "eager");

    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='']").click();
    expect(":iframe .test-options-target img").toHaveProperty("loading", "auto");
});

test("should not show the animation options if the image has a parent [data-oe-type='image']", async () => {
    const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    const editor = getEditor();
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    expect(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").toBeVisible();

    const optionTarget = queryFirst(":iframe .test-options-target");
    optionTarget.setAttribute("data-oe-type", "image");
    editor.shared.history.commit();
    await waitSidebarUpdated();
    expect(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").not.toHaveCount();
});

test("should not show the animation options if the image has is [data-oe-xpath]", async () => {
    const { getEditor, waitSidebarUpdated } = await setupWebsiteBuilder(`
        <div class="test-options-target">
            ${testImg}
        </div>
    `);
    const editor = getEditor();
    await contains(":iframe .test-options-target img").click();
    await waitSidebarUpdated();
    expect(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").toBeVisible();
    const optionTarget = queryFirst(":iframe .test-options-target img");
    optionTarget.setAttribute("data-oe-xpath", "/foo/bar");
    editor.shared.history.commit();

    await waitSidebarUpdated();
    expect(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").not.toHaveCount();
});

test("a changed animation is played when an edit moves its element into view", async () => {
    addBuilderOption({
        selector: "section",
        template: xml`
            <BuilderButton styleAction="'padding-top'" styleActionValue="'0px'">Padding</BuilderButton>
            <BuilderButton applyTo="'.o_animate'" classAction="'o_anim_rotate_in'">Rotate</BuilderButton>
        `,
    });
    await setupWebsiteBuilder(
        `
            <section style="padding-top: 5000px;">
                <div class="o_animate o_anim_fade_in" style="min-height: 100px;">Animated</div>
            </section>
        `,
        { styleContent, interactions: ["website.animation"] }
    );

    await contains(":iframe .o_animate").click();
    await contains("[data-class-action='o_anim_rotate_in']").click();
    expect(":iframe .o_animate").not.toHaveClass("o_visible");

    await contains("[data-style-action-value='0px']").click();
    await advanceTime(100);
    expect(":iframe .o_animate").toHaveClass(["o_visible", "o_animating"]);
});

test("an 'Every Time' animation stays in its final state when an edit moves it out of view", async () => {
    addBuilderOption({
        selector: "section",
        template: xml`
            <BuilderButton styleAction="'padding-top'" styleActionValue="'5000px'">Out</BuilderButton>
            <BuilderButton styleAction="'padding-top'" styleActionValue="'0px'">In</BuilderButton>
            <BuilderButton applyTo="'.o_animate'" classAction="'o_anim_rotate_in'">Rotate</BuilderButton>
        `,
    });
    await setupWebsiteBuilder(
        `<section><div class="o_animate o_anim_fade_in o_animate_both_scroll">Animated</div></section>`,
        { interactions: ["website.animation"] }
    );

    await contains(":iframe .o_animate").click();
    await contains("[data-style-action-value='5000px']").click();
    expect(":iframe .o_animate").toHaveClass("o_animated");

    await contains("[data-style-action-value='0px']").click();
    await contains("[data-class-action='o_anim_rotate_in']").click();
    expect(":iframe .o_animate").toHaveClass("o_animating");
    // End the animation without waiting for it.
    queryOne(":iframe .o_animate").dispatchEvent(
        new AnimationEvent("animationend", { elapsedTime: 1 })
    );
    await contains("[data-style-action-value='5000px']").click();
    expect(":iframe .o_animate").toHaveClass("o_animated");
});

describe("animation restart", () => {
    beforeEach(() => {
        // Each setup starts the interaction twice: in the public mode, then in
        // edit mode.
        patch(Animation.prototype, {
            setup() {
                super.setup();
                expect.step("start animation");
            },
        });
    });

    test("editing the content of an animated element does not restart its animation", async () => {
        const { getEditor } = await setupWebsiteBuilder(
            `<div class="o_animate o_anim_fade_in">Animated</div>`,
            { styleContent, interactions: ["website.animation"] }
        );
        expect.verifySteps(["start animation", "start animation"]);

        const textNode = queryOne(":iframe .o_animate").firstChild;
        setSelection({ anchorNode: textNode, anchorOffset: textNode.length });
        await insertText(getEditor(), "!");
        await advanceTime(100);
        expect(":iframe .o_animate").toHaveText("Animated!");
        expect.verifySteps([]);
    });

    test("previewing an option of a parent does not restart the animation", async () => {
        addBuilderOption({
            selector: "section",
            template: xml`<BuilderButton classAction="'test-class'">Test</BuilderButton>`,
        });
        await setupWebsiteBuilder(
            `<section><div class="o_animate o_anim_fade_in">Animated</div></section>`,
            { styleContent, interactions: ["website.animation"] }
        );
        await contains(":iframe .o_animate").click();
        expect.verifySteps(["start animation", "start animation"]);

        await contains("[data-class-action='test-class']").hover();
        expect(":iframe section").toHaveClass("test-class");
        await contains(":iframe .o_animate").hover();
        expect(":iframe section").not.toHaveClass("test-class");
        expect.verifySteps([]);
    });

    test("changing an animation option, undo and redo restart the animation", async () => {
        const { waitSidebarUpdated } = await setupWebsiteBuilder(
            `<div class="test-options-target">${getAnimatedImg("o_anim_rotate_in")}</div>`,
            { styleContent, interactions: ["website.animation"] }
        );
        await contains(":iframe .test-options-target img").click();
        await waitSidebarUpdated();
        expect.verifySteps(["start animation", "start animation"]);

        await setInputRange(".o_hb_options_container [data-label='Intensity'] input", 100);
        await waitSidebarUpdated();
        expect.verifySteps(["start animation"]);
        expect(":iframe img").toHaveStyle({ "--wanim-intensity": "100" });

        await contains("button[data-icon='undo']").click();
        await waitSidebarUpdated();
        expect.verifySteps(["start animation"]);
        expect(".o_hb_options_container [data-label='Intensity'] input").toHaveValue(50);
        expect(":iframe img").toHaveStyle({ "--wanim-intensity": "50" });

        await contains("button[data-icon='redo']").click();
        await waitSidebarUpdated();
        expect.verifySteps(["start animation"]);
        expect(".o_hb_options_container [data-label='Intensity'] input").toHaveValue(100);
        expect(":iframe img").toHaveStyle({ "--wanim-intensity": "100" });
    });

    test("an animation in a dropdown is played when changed, not when the dropdown opens", async () => {
        const { waitSidebarUpdated } = await setupWebsiteBuilder(
            `
                <div class="dropdown">
                    <div class="dropdown-menu">${getAnimatedImg("o_anim_rotate_in")}</div>
                </div>
            `,
            { loadIframeBundles: true, interactions: ["website.animation"] }
        );
        queryOne(":iframe .dropdown-menu").classList.add("show");
        expect(":iframe img").toHaveStyle({ "animation-name": "none" });

        await contains(":iframe img").click();
        await waitSidebarUpdated();
        await advanceTime(100);
        expect.verifySteps(["start animation", "start animation"]);

        await setInputRange(".o_hb_options_container [data-label='Intensity'] input", 100);
        await waitSidebarUpdated();
        await advanceTime(100);
        expect.verifySteps(["start animation"]);
        expect(":iframe img").toHaveClass("o_animating");
    });

    test("moving an 'On Scroll' animation or changing its scroll zone updates it without restarting it", async () => {
        addBuilderOption({
            selector: "img",
            template: xml`<BuilderButton styleAction="'margin-top'" styleActionValue="'100px'">Margin</BuilderButton>`,
        });
        const { waitSidebarUpdated } = await setupWebsiteBuilder(
            getAnimatedImg("o_animate_on_scroll o_anim_fade_in"),
            { styleContent, interactions: ["website.animation"] }
        );
        await contains(":iframe img").click();
        await waitSidebarUpdated();
        expect.verifySteps(["start animation", "start animation"]);
        const imgEl = queryOne(":iframe img");
        const initialDelay = imgEl.style.animationDelay;
        expect(initialDelay).not.toBe("");

        await contains("[data-style-action-value='100px']").click();
        await advanceTime(100);
        const movedDelay = imgEl.style.animationDelay;
        expect(movedDelay).not.toBe(initialDelay);

        await contains(".o_hb_options_container [data-label='Scroll Zone'] input:first").edit("50");
        await advanceTime(100);
        expect(imgEl.style.animationDelay).not.toBe(movedDelay);
        expect.verifySteps([]);
    });
});

test("switching between 'On Appearance' and 'On Scroll' restarts the animation", async () => {
    const { waitSidebarUpdated } = await setupWebsiteBuilder(getAnimatedImg("o_anim_fade_in"), {
        styleContent,
        interactions: ["website.animation"],
    });
    await contains(":iframe img").click();
    await waitSidebarUpdated();
    await advanceTime(100);
    const imgEl = queryOne(":iframe img");
    expect(imgEl.style.animationDelay).toBe("");

    // The "On Scroll" animation delay is set from the scroll position.
    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='onScroll']").click();
    await waitSidebarUpdated();
    await advanceTime(100);
    expect(imgEl).toHaveClass("o_animate_on_scroll");
    expect(imgEl.style.animationDelay).not.toBe("");

    await contains(".o_hb_options_container [data-label='Animation'] .dropdown-toggle").click();
    await contains(".o-dropdown--menu [data-action-value='onAppearance']").click();
    await waitSidebarUpdated();
    await advanceTime(100);
    expect(imgEl).not.toHaveClass("o_animate_on_scroll");
    expect(imgEl).toHaveClass("o_animating");
    expect(imgEl.style.animationDelay).toBe("");
});

test("an existing animation stays in its final state when moved, duplicated or restored", async () => {
    await setupWebsiteBuilder(
        `
            <section>
                <div class="container">
                    <div class="row">
                        <div class="col-lg-6 o_animate o_anim_rotate_in" style="animation-delay: 5s;"><p>Animated</p></div>
                        <div class="col-lg-6"><p>Other</p></div>
                    </div>
                </div>
            </section>
        `,
        { loadIframeBundles: true, interactions: ["website.animation"] }
    );
    await advanceTime(100);
    const animatedEl = queryOne(":iframe .o_animate");
    expect(animatedEl).toHaveClass("o_animated");
    expect(animatedEl).not.toHaveClass("o_animating");

    // Moving the element re-inserts it, which restarts its CSS animation.
    await contains(":iframe .o_animate").click();
    await contains(".overlay [data-icon='keyboard_arrow_right']").click();
    expect(":iframe .row > :nth-child(2)").toHaveClass("o_animate");
    expect(animatedEl).toHaveStyle({ "animation-name": "none" });

    await contains("[data-container-title='Column'] .oe_snippet_clone").click();
    expect(":iframe .o_animate").toHaveCount(2);
    expect(":iframe .o_animate").toHaveClass("o_animated");

    await contains("[data-container-title='Column'] .oe_snippet_remove").click();
    expect(":iframe .o_animate").toHaveCount(1);

    await contains("button[data-icon='undo']").click();
    expect(":iframe .o_animate").toHaveCount(2);
    expect(":iframe .o_animate").toHaveClass("o_animated");
});

test("all animated content is highlighted", async () => {
    await setupWebsiteBuilder(
        `
            <section>
                <p><span class="o_animated_text o_animate o_anim_fade_in">Animated text</span></p>
                <div class="o_animate o_anim_fade_in"><p>Animated</p></div>
                <img class="o_animate_on_hover" src='${base64Img}'>
            </section>
        `,
        { loadIframeBundles: true }
    );
    const textHighlightStyle = getComputedStyle(queryOne(":iframe .o_animated_text"), "::after");
    expect(textHighlightStyle.backgroundColor).toBe("rgba(0, 0, 0, 0)");
    expect(":iframe div.o_animate").toHaveStyle({ "outline-style": "none" });
    expect(":iframe .o_animate_on_hover").toHaveStyle({ "outline-style": "none" });

    await contains("#emphasize_animated_content_checkbox").click();
    expect(textHighlightStyle.backgroundColor).toBe("rgba(173, 255, 47, 0.2)");
    expect(":iframe .o_animated_text").toHaveStyle({ "outline-style": "none" });
    expect(":iframe div.o_animate").toHaveStyle({ "outline-style": "solid" });
    expect(":iframe .o_animate_on_hover").toHaveStyle({ "outline-style": "solid" });
});

test("o_animate should be normalized with loading=eager", async () => {
    await setupWebsiteBuilder(`
        <div class="test-options-target">
            <img class="o_animate" src='${base64Img}'>
        </div>
    `);
    // Should be normalized
    expect(":iframe .test-options-target img").toHaveProperty("loading", "eager");
});

describe("animate text in toolbar", () => {
    test("create a animated span with the selected text", async () => {
        const websiteBuilder = await setupWebsiteBuilder(`<p class="test">abcd</p>`);
        const editable = websiteBuilder.getEditableContent();
        const editor = websiteBuilder.getEditor();
        const selection = editable.ownerDocument.getSelection();

        // Move the selection to open the toolbar
        let textNode = editable.querySelector(".test").childNodes[0];
        selection.setBaseAndExtent(textNode, 1, textNode, 3);

        // click on animate and it create a span with the animation
        await expandToolbar();
        expect("button[title='Animate Text']").not.toHaveClass("active");
        await contains("button[title='Animate Text']").click();
        expect(":iframe span").toHaveText("bc");
        expect(":iframe span:contains('bc')").toHaveClass("o_animate");

        // Move the selection to close the animate popover and the span is still there
        textNode = editable.querySelector(".test").childNodes[0];
        selection.setBaseAndExtent(textNode, 0, textNode, 0);
        expect(":iframe span:contains('bc')").toHaveClass("o_animate");

        // undo removes the span
        editor.shared.history.undo();
        expect(":iframe span").toHaveCount(0);
    });

    test("animate text button aria-expanded should match whether its popover is open", async () => {
        const websiteBuilder = await setupWebsiteBuilder(`<p class="test">abcd</p>`);
        const editable = websiteBuilder.getEditableContent();
        const selection = editable.ownerDocument.getSelection();
        const textNode = editable.querySelector(".test").childNodes[0];
        selection.setBaseAndExtent(textNode, 1, textNode, 3);

        // The `active` class of these buttons means that a text effect is applied,
        // so the popup state is read from `aria-expanded`, checked here
        const isPopupOpen = (el) => el.getAttribute("aria-expanded") === "true";
        const expectAccessibleToolbar = () => {
            expectConsistentAriaStates(websiteBuilder.getEditor(), { isPopupOpen });
            expectAccessibleLabels();
        };

        await expandToolbar();
        expect("button[title='Animate Text']").toHaveAttribute("aria-haspopup", "dialog");
        expect("button[title='Animate Text']").toHaveAttribute("aria-expanded", "false");
        expectAccessibleToolbar();
        await contains("button[title='Animate Text']").click();
        await waitFor(".o_animate_text_popover");
        expect("button[title='Animate Text']").toHaveAttribute("aria-expanded", "true");
        expectAccessibleToolbar();

        await press("Escape");
        await waitForNone(".o_animate_text_popover");
        expect("button[title='Animate Text']").toHaveAttribute("aria-expanded", "false");
        expectAccessibleToolbar();
    });

    test("create one animated span per selected block", async () => {
        const websiteBuilder = await setupWebsiteBuilder(
            `
                <div class="test">
                    <h1 class="display-3" style="text-align: center;">Heading</h1>
                    <p class="lead" style="text-align: center;">Paragraph</p>
                </div>
            `,
            { styleContent, interactions: ["website.animation"] }
        );
        const editable = websiteBuilder.getEditableContent();
        const selection = editable.ownerDocument.getSelection();
        const heading = editable.querySelector(".test h1");
        const paragraph = editable.querySelector(".test p");

        selection.setBaseAndExtent(
            heading.firstChild,
            0,
            paragraph.firstChild,
            paragraph.firstChild.length
        );

        await expandToolbar();
        await contains("button[title='Animate Text']").click();

        expect(":iframe .test > h1 > span.o_animated_text.o_animate").toHaveText("Heading");
        expect(":iframe .test > p > span.o_animated_text.o_animate").toHaveText("Paragraph");
        expect(":iframe .test .o_animated_text").toHaveCount(2);
        expect(":iframe .test .o_animated_text").toHaveClass("o_animating");
        expect(":iframe span > h1").not.toHaveCount();
        expect(":iframe span > p").not.toHaveCount();
        expect(heading).toHaveClass("display-3");
        expect(heading.style.textAlign).toBe("center");
        expect(paragraph).toHaveClass("lead");
        expect(paragraph.style.textAlign).toBe("center");

        await contains("button[title=Reset]").click();
        expect(":iframe .test .o_animated_text").not.toHaveCount();
        expect(":iframe .test > h1.display-3").toHaveText("Heading");
        expect(":iframe .test > p.lead").toHaveText("Paragraph");
    });

    test("does not create separate animated spans around a line break", async () => {
        const websiteBuilder = await setupWebsiteBuilder(
            `<h1 class="test"><span class="display-4-fs">Embark on your<br>Next Adventure</span></h1>`
        );
        const editable = websiteBuilder.getEditableContent();
        const selection = editable.ownerDocument.getSelection();
        const heading = editable.querySelector(".test");
        const animatedText = heading.querySelector(".display-4-fs");
        const firstLine = animatedText.firstChild;
        const secondLine = animatedText.lastChild;

        selection.setBaseAndExtent(firstLine, 0, secondLine, "Next".length);

        await expandToolbar();
        await contains("button[title='Animate Text']").click();

        expect(":iframe .test > .o_animated_text").toHaveCount(1);
        expect(":iframe .test > .o_animated_text:eq(0) > .display-4-fs").toHaveText(
            "Embark on your\nNext"
        );
        expect(":iframe .test").toHaveText("Embark on your\nNext Adventure");
    });

    test("change existing animated span with a collapsed selection inside it", async () => {
        const websiteBuilder = await setupWebsiteBuilder(
            `<p class="test">a<span class="o_animated_text o_animate o_anim_fade_in o_animate_preview">bc</span>d</p>`
        );
        const editable = websiteBuilder.getEditableContent();

        // put cursor inside the text in the span
        const textNode = editable.querySelector(".test span").childNodes[0];
        setSelection({ anchorNode: textNode, anchorOffset: 1 });

        // animate is marked active
        await expandToolbar();
        expect("button[title='Animate Text']").toHaveClass("active");
        await contains("button[title='Animate Text']").click();
        expect(":iframe span:contains('bc')").not.toHaveClass("o_anim_rotate_in");
        expect(":iframe span:contains('bc')").toHaveClass("o_anim_fade_in");

        // "reset" removes the animation on the whole span
        await contains("button[title=Reset]").click();
        expect(":iframe span").toHaveCount(0);
        expect(":iframe .test").toHaveText("abcd");
    });

    test("change existing animated span by selecting the exact text", async () => {
        const websiteBuilder = await setupWebsiteBuilder(
            `<p class="test">a<span class="o_animated_text o_animate o_anim_fade_in o_animate_preview">bc</span>d</p>`
        );
        const editable = websiteBuilder.getEditableContent();
        const selection = editable.ownerDocument.getSelection();

        // select the text in the span
        const textNode = editable.querySelector(".test span").childNodes[0];
        selection.setBaseAndExtent(textNode, 0, textNode, 2);

        // animate is marked active
        await expandToolbar();
        expect("button[title='Animate Text']").toHaveClass("active");
        await contains("button[title='Animate Text']").click();
        expect(":iframe span:contains('bc')").not.toHaveClass("o_anim_rotate_in");
        expect(":iframe span:contains('bc')").toHaveClass("o_anim_fade_in");

        // click on an animation effect and it is changed on the span
        await contains("div:has(>div[data-action-value=o_anim_rotate_in]) + button").click();
        await contains("div[data-action-value=o_anim_rotate_in]:not(.d-none *)").click();
        expect(":iframe span:contains('bc')").toHaveClass("o_anim_rotate_in");
        expect(":iframe span:contains('bc')").not.toHaveClass("o_anim_fade_in");

        // undo restore the classes
        await contains("button[data-icon='undo']").click();
        expect(":iframe span:contains('bc')").not.toHaveClass("o_anim_rotate_in");
        expect(":iframe span:contains('bc')").toHaveClass("o_anim_fade_in");

        // reset removes the span
        await contains(":iframe span").click(); // move the selection around to make the toolbar re-appear
        selection.setBaseAndExtent(textNode, 0, textNode, 2);
        await expandToolbar();
        await contains("button[title='Animate Text']").click();
        await contains("button[title=Reset]").click();
        expect(":iframe span").toHaveCount(0);
        expect(":iframe .test").toHaveText("abcd");
    });

    test("clicking on animate when popover is open", async () => {
        const websiteBuilder = await setupWebsiteBuilder(
            `<p class="test">a<span class="o_animated_text">bc</span>d</p>`
        );
        const editable = websiteBuilder.getEditableContent();
        const selection = editable.ownerDocument.getSelection();

        // select the text in the span
        const textNode = editable.querySelector(".test span").childNodes[0];
        selection.setBaseAndExtent(textNode, 0, textNode, 2);

        // animate is marked active
        await expandToolbar();
        expect("button[title='Animate Text']").toHaveClass("active");
        await contains("button[title='Animate Text']").click();
        expect("div[data-class-action=o_animate]").toHaveCount(1);

        await contains("button[title='Animate Text']").click();
        expect("div[data-class-action=o_animate]").toHaveCount(1);
    });

    test("set animation with a selection overlapping existing animated span (start of span in selection)", async () => {
        const websiteBuilder = await setupWebsiteBuilder(
            `<p class="test">a<span class="o_animated_text">bc</span>d</p>`
        );
        const editable = websiteBuilder.getEditableContent();
        const selection = editable.ownerDocument.getSelection();

        const test = editable.querySelector(".test");
        const span = editable.querySelector(".test span");

        selection.setBaseAndExtent(test.childNodes[0], 0, span.childNodes[0], 1);

        await expandToolbar();
        expect("button[title='Animate Text']").not.toHaveClass("active");
        await contains("button[title='Animate Text']").click();
        expect(":iframe span:eq(0)").toHaveText("ab");
        expect(":iframe span:eq(1)").toHaveText("c");
    });

    test("set animation with a selection overlapping existing animated span (end of span in selection)", async () => {
        const websiteBuilder = await setupWebsiteBuilder(
            `<p class="test">a<span class="o_animated_text">bc</span>d</p>`
        );
        const editable = websiteBuilder.getEditableContent();
        const selection = editable.ownerDocument.getSelection();

        const test = editable.querySelector(".test");
        const span = editable.querySelector(".test span");

        selection.setBaseAndExtent(span.childNodes[0], 1, test.childNodes[2], 1);

        await expandToolbar();
        expect("button[title='Animate Text']").not.toHaveClass("active");
        await contains("button[title='Animate Text']").click();
        expect(":iframe span:eq(0)").toHaveText("b");
        expect(":iframe span:eq(1)").toHaveText("cd");
    });

    test("set animation with a selection contained inside an existing animated span", async () => {
        const websiteBuilder = await setupWebsiteBuilder(
            `<p class="test">a<span class="o_animated_text" other-attribute>bcd</span>e</p>`
        );
        const editable = websiteBuilder.getEditableContent();
        const selection = editable.ownerDocument.getSelection();

        const span = editable.querySelector(".test span");

        selection.setBaseAndExtent(span.childNodes[0], 1, span.childNodes[0], 2);

        await expandToolbar();
        expect("button[title='Animate Text']").not.toHaveClass("active");
        await contains("button[title='Animate Text']").click();
        expect(":iframe span[other-attribute]:eq(0)").toHaveText("b");
        expect(":iframe span:not([other-attribute])").toHaveText("c");
        expect(":iframe span[other-attribute]:eq(1)").toHaveText("d");
    });

    test("reset animation with a selection containing and overlapping existing animated spans", async () => {
        const websiteBuilder = await setupWebsiteBuilder(
            `<p class="test">a<span class="o_animated_text">bc</span>d<span class="o_animated_text">ef</span>g<span class="o_animated_text">hi</span>j</p>`
        );
        const editable = websiteBuilder.getEditableContent();
        const selection = editable.ownerDocument.getSelection();

        const test = editable.querySelector(".test");

        selection.setBaseAndExtent(
            test.childNodes[1].childNodes[0],
            1,
            test.childNodes[5].childNodes[0],
            1
        );

        await expandToolbar();
        expect("button[title='Animate Text']").not.toHaveClass("active");
        await contains("button[title='Animate Text']").click();
        expect(":iframe span:eq(0)").toHaveText("b");
        expect(":iframe span:eq(1)").toHaveText("cdefgh");
        expect(":iframe span:eq(2)").toHaveText("i");

        // click reset to remove the selected span
        await contains("button[title=Reset]").click();
        expect(":iframe span:eq(0)").toHaveText("b");
        expect(":iframe span:eq(1)").toHaveText("i");
        expect(":iframe .test").toHaveText("abcdefghij");
    });

    test("tool is active when text in span is selected even if there are unselected empty node at the end", async () => {
        await setupWebsiteBuilder(
            `<p class="test">a<span class="o_animated_text">bc<svg/></span>d</p>`
        );
        const span = queryOne(":iframe span");
        setSelection({ anchorNode: span, anchorOffset: 0, focusNode: span, focusOffset: 1 });
        await expandToolbar();
        expect("button[title='Animate Text']").toHaveClass("active");
    });

    test("Applied animation from floating toolbar should not reset", async () => {
        await setupWebsiteBuilder(`<div>
            <h5>About us</h5>
            <p>We are a team of passionate people whose goal is to improve everyone's life through disruptive products. We build great products to solve your business problems.
            <br><br>Our products are designed for small to medium size companies willing to optimize their performance.</p>
        </div>`);
        const paragraphEl = queryOne(":iframe p");
        setSelection({
            anchorNode: paragraphEl.firstChild,
            anchorOffset: 0,
            focusNode: paragraphEl.lastChild,
            focusOffset: paragraphEl.lastChild.length,
        });
        await waitFor(".o-we-toolbar");
        await expandToolbar();

        // Apply text highlight from the floating toolbar.
        await contains(".o-we-toolbar button[title='Apply highlight']").click();
        await contains(".o_popover .o_text_highlight_underline").click();

        // Reselect all the text in the paragraph and reopen toolbar.
        await thirdClick(paragraphEl);
        await advanceTime(500);
        await waitFor(".o-we-toolbar");
        await expandToolbar();

        // Apply the default animation to the selected text.
        await contains(".o-we-toolbar button[title='Animate Text']").click();

        // Reselect all the text again and verify animate button remains active.
        await thirdClick(paragraphEl);
        await advanceTime(500);
        await waitFor(".o-we-toolbar");
        await expandToolbar();

        expect("button[title='Animate Text']").toHaveClass("active");
    });
});
