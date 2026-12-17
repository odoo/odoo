import { describe, expect, mockFetch, test } from "@odoo/hoot";
import {
    click,
    dblclick,
    hover,
    press,
    queryOne,
    waitFor,
    manuallyDispatchProgrammaticEvent,
    queryAll,
} from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { contains } from "@web/../tests/web_test_helpers";
import { base64Img, setupEditor } from "./_helpers/editor";
import { getContent, moveSelectionOutsideEditor } from "./_helpers/selection";
import { redo, undo } from "./_helpers/user_actions";
import { expectElementCount } from "./_helpers/ui_expectations";
import { getMimetype } from "@html_editor/utils/image";

const imageHtml = `<p><img class="img-fluid" src="${base64Img}"></p>`;
const imageP2Html = `<p><img class="img-fluid p-2" src="${base64Img}"></p>`;
const imageFloatHtml = `<p><img class="img-fluid float-start" src="${base64Img}"></p>`;

test.tags("desktop");
test("image can be selected", async () => {
    const { plugins } = await setupEditor(`
        <img src="${base64Img}">
    `);

    await click("img");
    await waitFor(".o-we-toolbar");
    expect(".btn-group button[name='image_preview']").toHaveCount(1);
    const selectionPlugin = plugins.get("selection");
    expect(selectionPlugin.getTargetedNodes()[0].tagName).toBe("IMG");
});

test.tags("desktop");
test("Can change an image size", async () => {
    await setupEditor(`
        <img class="img-fluid test-image" src="${base64Img}">
    `);
    await click("img.test-image");
    await waitFor(".o-we-toolbar");
    expect(queryOne("img").style.width).toBe("");

    await click(".o-we-toolbar [data-group-id='image_actions'] .dropdown-toggle");
    await animationFrame();
    await click(".image_size_selector .dropdown-item:contains('100%')");
    expect(queryOne("img").style.width).toBe("100%");

    await click(".o-we-toolbar [data-group-id='image_actions'] .dropdown-toggle");
    await animationFrame();
    await click(".image_size_selector .dropdown-item:contains('75%')");
    expect(queryOne("img").style.width).toBe("75%");

    await click(".o-we-toolbar [data-group-id='image_actions'] .dropdown-toggle");
    await animationFrame();
    await click(".image_size_selector .dropdown-item:contains('50%')");
    expect(queryOne("img").style.width).toBe("50%");

    await click(".o-we-toolbar [data-group-id='image_actions'] .dropdown-toggle");
    await animationFrame();
    await click(".image_size_selector .dropdown-item:contains('25%')");
    expect(queryOne("img").style.width).toBe("25%");

    await click(".o-we-toolbar [data-group-id='image_actions'] .dropdown-toggle");
    await animationFrame();
    await click(".image_size_selector .dropdown-item:contains('Default')");
    expect(queryOne("img").style.width).toBe("");
});

test.tags("desktop");
test("image should show actual width if set to default size", async () => {
    await setupEditor(`
        <img src="${base64Img}" style="width: 50%;">
    `);
    await click("img");
    await waitFor(".o-we-toolbar");
    expect(queryOne(".o-we-toolbar .dropdown-toggle[title^='Resize image']")).toHaveText("50%");
    await click(".o-we-toolbar .dropdown-toggle[title^='Resize image']");
    await animationFrame();
    await click(".image_size_selector .dropdown-item:contains('Default')");
    await animationFrame();
    expect(queryOne(".o-we-toolbar .dropdown-toggle[title^='Resize image']")).toHaveText(
        queryOne("img").getBoundingClientRect().width + "px"
    );
});

test.tags("desktop");
test("should show the current image size as active when opening the dropdown", async () => {
    await setupEditor(`
        <img class="img-fluid test-image" src="${base64Img}" style="width: 37%;">
    `);
    await click("img.test-image");
    await waitFor(".o-we-toolbar");
    const sizeToggle = ".o-we-toolbar .dropdown-toggle[title^='Resize image']";

    await click(sizeToggle);
    await animationFrame();
    // A custom width matches none of the preset sizes.
    expect(".image_size_selector .dropdown-item.active").toHaveCount(0);
    await click(".image_size_selector .dropdown-item:contains('50%')");
    await animationFrame();

    await click(sizeToggle);
    await animationFrame();
    expect(".image_size_selector .dropdown-item.active").toHaveText("50%");
    await click(".image_size_selector .dropdown-item:contains('Default')");
    await animationFrame();

    await click(sizeToggle);
    await animationFrame();
    expect(".image_size_selector .dropdown-item.active").toHaveText("Default");
});

test.tags("desktop");
test("Can undo the image sizing", async () => {
    const { editor } = await setupEditor(`
        <img class="img-fluid test-image" src="${base64Img}">
    `);
    await click("img.test-image");
    await waitFor(".o-we-toolbar");

    await click(".o-we-toolbar [data-group-id='image_actions'] .dropdown-toggle");
    await animationFrame();
    await click(".image_size_selector .dropdown-item:contains('100%')");
    expect(queryOne("img").style.width).toBe("100%");

    undo(editor);
    expect(queryOne("img").style.width).toBe("");
});

test.tags("desktop");
test("The image size shown in the toolbar updates with undo and redo", async () => {
    const { editor } = await setupEditor(`
        <img class="img-fluid test-image" src="${base64Img}">
    `);
    await click("img.test-image");
    await waitFor(".o-we-toolbar");
    const sizeToggle = ".o-we-toolbar .dropdown-toggle[title^='Resize image']";

    await click(".o-we-toolbar [data-group-id='image_actions'] .dropdown-toggle");
    await animationFrame();
    await click(".image_size_selector .dropdown-item:contains('100%')");
    await animationFrame();
    expect(queryOne(sizeToggle)).toHaveText("100%");

    undo(editor);
    await animationFrame();
    expect(queryOne("img").style.width).toBe("");
    expect(queryOne(sizeToggle)).toHaveText(queryOne("img").getBoundingClientRect().width + "px");

    redo(editor);
    await animationFrame();
    expect(queryOne("img").style.width).toBe("100%");
    expect(queryOne(sizeToggle)).toHaveText("100%");
});

test("Can change the padding of an image", async () => {
    await setupEditor(`
        <img class="img-fluid test-image" src="${base64Img}">
    `);
    await click("img.test-image");
    await waitFor(".o-we-toolbar");

    await click(".o-we-toolbar .dropdown-toggle[title^='Set image padding']");
    await animationFrame();
    await click(".o-dropdown--menu span:contains('Small')");
    await animationFrame();
    expect("img").toHaveClass("p-1");

    await click(".o-we-toolbar .dropdown-toggle[title^='Set image padding']");
    await animationFrame();
    await click(".o-dropdown--menu span:contains('Medium')");
    await animationFrame();
    expect("img").not.toHaveClass("p-1");
    expect("img").toHaveClass("p-2");

    await click(".o-we-toolbar .dropdown-toggle[title^='Set image padding']");
    await animationFrame();
    await click(".o-dropdown--menu span:contains('Large')");
    await animationFrame();
    expect("img").not.toHaveClass("p-2");
    expect("img").toHaveClass("p-3");

    await click(".o-we-toolbar .dropdown-toggle[title^='Set image padding']");
    await animationFrame();
    await click(".o-dropdown--menu span:contains('XL')");
    await animationFrame();
    expect("img").not.toHaveClass("p-3");
    expect("img").toHaveClass("p-5");

    await click(".o-we-toolbar .dropdown-toggle[title^='Set image padding']");
    await animationFrame();
    await click(".o-dropdown--menu span:contains('None')");
    await animationFrame();
    expect("img").not.toHaveClass("p-5");
});

test.tags("desktop");
test("should show the current image padding as active when opening the dropdown", async () => {
    await setupEditor(`
        <img class="img-fluid test-image" src="${base64Img}">
    `);
    await click("img.test-image");
    await waitFor(".o-we-toolbar");

    await click(".o-we-toolbar .dropdown-toggle[title^='Set image padding']");
    await animationFrame();
    expect(".o-dropdown--menu .dropdown-item.active").toHaveText("None");
    await click(".o-dropdown--menu span:contains('Medium')");
    await animationFrame();

    await click(".o-we-toolbar .dropdown-toggle[title^='Set image padding']");
    await animationFrame();
    expect("img").toHaveClass("p-2");
    expect(".o-dropdown--menu .dropdown-item.active").toHaveText("Medium");
});

test("Can undo the image padding", async () => {
    const { editor } = await setupEditor(`
        <img class="img-fluid test-image" src="${base64Img}" alt="description" title="tooltip">
    `);
    await click("img.test-image");
    await waitFor(".o-we-toolbar");

    await click(".o-we-toolbar .dropdown-toggle[title^='Set image padding']");
    await animationFrame();
    await click(".o-dropdown--menu span:contains('Small')");
    await animationFrame();
    expect("img").toHaveClass("p-1");

    undo(editor);
    await animationFrame();
    expect("img").not.toHaveClass("p-1");
});

test.tags("desktop");
test("Can preview an image", async () => {
    await setupEditor(`
        <img class="img-fluid test-image" src="${base64Img}">
    `);
    await click("img.test-image");
    await waitFor(".o-we-toolbar");
    await click(".o-we-toolbar button[name='image_preview']");
    await animationFrame();
    expect(".o-FileViewer").toHaveCount(1);
});

test.tags("desktop");
test("Can delete an image", async () => {
    await setupEditor(`
        <p> <img class="img-fluid test-image" src="${base64Img}"> </p>
    `);
    expect(".test-image").toHaveCount(1);
    await click("img");
    await waitFor(".o-we-toolbar");
    expect("button[name='image_delete']").toHaveCount(1);
    await click("button[name='image_delete']");
    await animationFrame();
    expect(".test-image").toHaveCount(0);
});

test.tags("desktop");
test("Can delete an image with display block style applied", async () => {
    await setupEditor(`
        <p><img class="img-fluid test-image d-block" src="${base64Img}"></p>
    `);
    await click("img");
    await expectElementCount(".o-we-toolbar button[name='image_delete']", 1);
    await click("button[name='image_delete']");
    await animationFrame();
    await expectElementCount(".test-image", 0);
});

test.tags("desktop");
test("Deleting an image that is alone inside `p` should set selection at start of `p`", async () => {
    const { el } = await setupEditor(`<p><img>[]</p>`);
    await click("img");
    await waitFor('.o-we-toolbar[data-namespace="image"');
    expect("button[name='image_delete']").toHaveCount(1);
    await click("button[name='image_delete']");
    await animationFrame();
    expect(".test-image").toHaveCount(0);
    expect(getContent(el)).toBe(
        `<p o-we-hint-text='Type "/" for commands' class="o-we-hint">[]<br></p>`
    );
});

test.tags("desktop");
test("Deleting an image that is the only content inside a <p> tag should place the selection at the start of the <p>", async () => {
    const { el } = await setupEditor(`<p>abc<img>[]</p>`);
    await click("img");
    await waitFor('.o-we-toolbar[data-namespace="image"');
    expect("button[name='image_delete']").toHaveCount(1);
    await click("button[name='image_delete']");
    await animationFrame();
    expect(".test-image").toHaveCount(0);
    expect(getContent(el)).toBe(`<p>abc[]</p>`);
});

test.tags("desktop");
test("Toolbar detect image namespace even if it is the only child of a p", async () => {
    await setupEditor(`
        <p><img class="img-fluid test-image" src="${base64Img}"></p>
    `);
    expect(".test-image").toHaveCount(1);
    await click("img");
    await waitFor(".o-we-toolbar");
    expect("button[name='image_delete']").toHaveCount(1);
});

test.tags("desktop");
test("Toolbar detects image namespace when there is text next to it", async () => {
    await setupEditor(`
        <p><img class="img-fluid test-image" src="${base64Img}">abc</p>
    `);
    expect(".test-image").toHaveCount(1);
    await click("img");
    await waitFor(".o-we-toolbar");
    expect("button[name='image_delete']").toHaveCount(1);
});

test.tags("desktop");
test("Toolbar should not be namespaced for image", async () => {
    await setupEditor(`
        <p>a[bc<img class="img-fluid test-image" src="${base64Img}">]def</p>
    `);
    await waitFor(".o-we-toolbar");
    expect("button[name='image_delete']").toHaveCount(0);
});

test.tags("desktop");
test("can add link on an image", async () => {
    await setupEditor(`
        <img src="${base64Img}">
    `);
    const img = queryOne("img");
    await click("img");
    await waitFor(".o-we-toolbar");
    await click("button[name='link']");
    await animationFrame();

    await contains(".o-we-linkpopover input.o_we_href_input_link").fill("http://odoo.com/");
    await animationFrame();
    expect(img.parentElement.tagName).toBe("A");
    expect(img.parentElement).toHaveAttribute("href", "http://odoo.com/");
});

test.tags("desktop");
test("can undo adding link to image", async () => {
    const { editor } = await setupEditor(`
        <img src="${base64Img}">
    `);
    const img = queryOne("img");
    await click("img");
    await waitFor(".o-we-toolbar");
    await click("button[name='link']");
    await animationFrame();
    await contains(".o-we-linkpopover input.o_we_href_input_link").fill("http://odoo.com/");
    await animationFrame();
    expect(img.parentElement.tagName).toBe("A");

    undo(editor);
    await animationFrame();
    expect(img.parentElement.tagName).toBe("DIV");
});

test.tags("desktop");
test("can remove the link of an image", async () => {
    await setupEditor(`
        <a href="http://test.test/"><img src="${base64Img}"></a>
    `);
    const img = queryOne("img");
    await click("img");
    await waitFor(".o-we-toolbar");
    expect("button[name='unlink']").toHaveCount(1);
    await click("button[name='unlink']");
    await animationFrame();
    expect(img.parentElement.tagName).toBe("DIV");
    await expectElementCount(".o-we-linkpopover", 0);
});

test.tags("desktop");
test("can undo link removing of an image", async () => {
    const { editor } = await setupEditor(`
        <a href="http://test.test/"><img src="${base64Img}"></a>
    `);
    const img = queryOne("img");
    await click("img");
    await waitFor(".o-we-toolbar");
    await click("button[name='unlink']");
    await animationFrame();
    expect(img.parentElement.tagName).toBe("DIV");

    undo(editor);
    await animationFrame();
    expect(img.parentElement.tagName).toBe("A");
});

test.tags("desktop");
test("image toolbar should open on click even if selection is not in editable", async () => {
    const { el, editor } = await setupEditor(`
        <img src="${base64Img}">
    `);

    el.focus();
    moveSelectionOutsideEditor();
    const selectionData = editor.shared.selection.getSelectionData();
    expect(document.activeElement).toBe(el);
    expect(selectionData.documentSelectionIsInEditable).toBe(false);
    await click("img");
    await expectElementCount(".o-we-toolbar", 1);
});

test.tags("desktop");
test("Preview an image on dblclick", async () => {
    await setupEditor(`
        <img class="img-fluid test-image" src="${base64Img}">
    `);
    await dblclick("img.test-image");
    await animationFrame();
    expect(".o-FileViewer").toHaveCount(1);
});

test.tags("desktop");
test("should select image on pointerdown (1)", async () => {
    const { plugins } = await setupEditor(`
        <img src="${base64Img}">
        <p>test[]</p>
    `);

    const imgElement = document.querySelector("img");
    await manuallyDispatchProgrammaticEvent(imgElement, "pointerdown");
    await animationFrame();

    const selectionPlugin = plugins.get("selection");
    const targetedNodes = selectionPlugin.getTargetedNodes();

    expect(targetedNodes.length).toBe(1);

    const selectedNode = targetedNodes[0];
    expect(selectedNode.tagName).toBe("IMG");
});

test.tags("desktop");
test("should select image on pointerdown (2)", async () => {
    const { plugins } = await setupEditor(`
        <div><img src="${base64Img}"><u>hello</u></div>
    `);

    const imgElement = document.querySelector("img");
    await manuallyDispatchProgrammaticEvent(imgElement, "pointerdown");
    await animationFrame();

    const selectionPlugin = plugins.get("selection");
    const targetedNodes = selectionPlugin.getTargetedNodes();

    expect(targetedNodes.length).toBe(1);

    const selectedNode = targetedNodes[0];
    expect(selectedNode.tagName).toBe("IMG");
});

test.tags("desktop");
test("Correctly determine the mimetype of an image with wrong extension", async () => {
    const imgSrc = "/web/image/wrongExtension.jpeg";
    mockFetch((url) => {
        if (url === imgSrc) {
            return new Response("", { headers: new Headers([["content-Type", "image/png"]]) });
        }
    });
    const imageEl = document.createElement("img");
    imageEl.setAttribute("src", imgSrc);
    const mimetype = await getMimetype(imageEl);
    expect(mimetype).toBe("image/png");
});

test.tags("desktop");
test("image alignment option should be available for images", async () => {
    await setupEditor(`
        <p><img class="img-fluid test-image" src="${base64Img}"></p>
    `);
    await click("img.test-image");
    await waitFor(".o-we-toolbar");
    expectElementCount(".o-we-toolbar button[title^='Set image alignment']", 1);
});

test.tags("desktop");
test("change image's alignment to 'Wrap text'", async () => {
    await setupEditor(`
        <p><img class="img-fluid" src="${base64Img}"></p>
    `);
    await click("img");
    await waitFor(".o-we-toolbar");
    await click(".o-we-toolbar button[title^='Set image alignment']");
    await animationFrame();
    await click(".o-we-toolbar-dropdown .btn[title='Wrap text']");
    await animationFrame();
    expect("img").toHaveClass("float-start");
});

test.tags("desktop");
test("change image's alignment to 'Break text'", async () => {
    await setupEditor(`
        <p><img class="img-fluid" src="${base64Img}"></p>
    `);
    await click("img");
    await waitFor(".o-we-toolbar");
    await click(".o-we-toolbar button[title^='Set image alignment']");
    await animationFrame();
    await click(".o-we-toolbar-dropdown .btn[title='Break text']");
    await animationFrame();
    expect("img").toHaveClass("d-block");
});

test.tags("desktop");
test("change image's alignment to 'Wrap text' then 'Break text' then 'Inline'", async () => {
    await setupEditor(`
        <p><img class="img-fluid" src="${base64Img}"></p>
    `);
    await click("img");
    await waitFor(".o-we-toolbar");
    await click(".o-we-toolbar button[title^='Set image alignment']");
    await animationFrame();
    await click(".o-we-toolbar-dropdown .btn[title='Wrap text']");
    await animationFrame();
    expect("img").toHaveClass("float-start");
    expect("img").not.toHaveClass("d-block");

    await click(".o-we-toolbar button[title^='Set image alignment']");
    await animationFrame();
    await click(".o-we-toolbar-dropdown .btn[title='Break text']");
    await animationFrame();
    expect("img").not.toHaveClass("float-start");
    expect("img").toHaveClass("d-block");

    await click(".o-we-toolbar button[title^='Set image alignment']");
    await animationFrame();
    await click(".o-we-toolbar-dropdown .btn[title='Inline']");
    await animationFrame();
    expect("img").not.toHaveClass("float-start");
    expect("img").not.toHaveClass("d-block");
    expect("img").toHaveClass("img-fluid");
});

test.tags("desktop");
test("changing image alignment should not remove any existing classes", async () => {
    await setupEditor(`
        <p><img class="img-fluid p-2" src="${base64Img}"></p>
    `);
    await click("img");
    await waitFor(".o-we-toolbar");
    await click(".o-we-toolbar button[title^='Set image alignment']");
    await animationFrame();
    await click(".o-we-toolbar-dropdown .btn[title='Wrap text']");
    await animationFrame();
    expect("img").toHaveClass("p-2 img-fluid float-start");
});

test.tags("desktop");
test("test order of image options in image toolbar", async () => {
    await setupEditor(`<img src="${base64Img}">`);
    await click("img");
    await waitFor(".o-we-toolbar");

    const toolbarGroups = queryAll(".o-we-toolbar .btn-group");
    expect(toolbarGroups).toHaveCount(5);
    expect(toolbarGroups.map((g) => g.dataset.groupId)).toEqual([
        "image_modifiers",
        "image_actions",
        "image_link",
        "image_replace",
        "image_delete",
    ]);

    // Titles without the current value of the selectors (e.g. "Set image alignment: Inline")
    const getTitle = (b) => b.getAttribute("title").replace(/: .*$/, "");
    expect(
        queryAll(".o-we-toolbar .btn-group[data-group-id='image_modifiers'] .btn").map(getTitle)
    ).toMatchObject(["Set image alignment", "Set image padding", "Crop image"]);

    expect(
        queryAll(".o-we-toolbar .btn-group[data-group-id='image_actions'] .btn").map(getTitle)
    ).toMatchObject(["Resize image", "Preview image"]);
});

async function openImageDropdown(buttonName) {
    await click("img");
    await waitFor(".o-we-toolbar");
    await click(`.o-we-toolbar button[name='${buttonName}']`);
}

function getDropdownItem(label) {
    return queryOne(`.o-dropdown-item:contains('${label}')`);
}

describe("Image size preview with mouse hover", () => {
    test.tags("desktop");
    test("should preview different image sizes on hover, revert on mouse leave, and commit on click", async () => {
        const { el } = await setupEditor(`<p><img src="/web/static/img/logo2.png"></p>`);
        await openImageDropdown("image_size");
        await expectElementCount(".image_size_selector", 1);
        await hover(getDropdownItem("100%"));
        expect(queryOne("img").style.width).toBe("100%");

        await hover(getDropdownItem("50%"));
        expect(queryOne("img").style.width).toBe("50%");

        await hover(getDropdownItem("25%"));
        expect(queryOne("img").style.width).toBe("25%");

        await hover(el);
        expect(queryOne("img").style.width).toBe("");

        await hover(getDropdownItem("50%"));
        await animationFrame();
        expect("img").toHaveStyle({ width: "50%" }, { inline: true });

        await click(getDropdownItem("50%"));
        await animationFrame();
        expect(".image_size_selector").toHaveCount(0);
        expect("img").toHaveStyle({ width: "50%" }, { inline: true });
    });

    test.tags("desktop");
    test("should revert preview when mouse leaves without applying image size (existing size)", async () => {
        const { el } = await setupEditor(
            `<p><img src="/web/static/img/logo2.png" style="width: 50%;"></p>`
        );
        await openImageDropdown("image_size");
        await expectElementCount(".image_size_selector", 1);
        await hover(getDropdownItem("25%"));
        expect(queryOne("img").style.width).toBe("25%");

        await hover(el);
        expect(queryOne("img").style.width).toBe("50%");
    });
});

describe("Image size preview with keyboard", () => {
    test.tags("desktop");
    test("should preview different image sizes while navigating with keyboard and revert on Escape", async () => {
        await setupEditor(`<p><img src="/web/static/img/logo2.png"></p>`);
        await openImageDropdown("image_size");
        await expectElementCount(".image_size_selector", 1);
        await press("ArrowDown");
        expect(getDropdownItem("Default")).toBeFocused();

        await press("ArrowDown");
        expect(getDropdownItem("100%")).toBeFocused();
        expect(queryOne("img").style.width).toBe("100%");

        await press("ArrowDown");
        expect(getDropdownItem("75%")).toBeFocused();
        expect(queryOne("img").style.width).toBe("75%");

        await press("ArrowDown");
        expect(getDropdownItem("50%")).toBeFocused();
        expect(queryOne("img").style.width).toBe("50%");

        await press("Escape");
        await animationFrame();
        expect(queryOne("img").style.width).toBe("");
    });

    test.tags("desktop");
    test("should revert preview when Escape closes the dropdown (existing size)", async () => {
        await setupEditor(`<p><img src="/web/static/img/logo2.png" style="width: 50%;"></p>`);
        await openImageDropdown("image_size");
        await expectElementCount(".image_size_selector", 1);
        await press("ArrowDown");
        await press("ArrowDown");

        expect(getDropdownItem("100%")).toBeFocused();
        expect(queryOne("img").style.width).toBe("100%");

        await press("Escape");
        await animationFrame();
        expect(queryOne("img").style.width).toBe("50%");
    });
});

describe("Image size preview with mixed interactions", () => {
    test.tags("desktop");
    test("should update preview when switching from hover to keyboard navigation, and revert on Escape", async () => {
        await setupEditor(`<p><img src="/web/static/img/logo2.png" style="width: 50%;"></p>`);
        await openImageDropdown("image_size");
        await expectElementCount(".image_size_selector", 1);

        await hover(getDropdownItem("25%"));
        expect(queryOne("img").style.width).toBe("25%");

        await press("ArrowDown");
        expect(getDropdownItem("Default")).toBeFocused();
        expect(queryOne("img").style.width).toBe("");

        await press("Escape");
        await animationFrame();
        expect(queryOne("img").style.width).toBe("50%");
    });
});

describe("Image padding preview with mouse hover", () => {
    test.tags("desktop");
    test("should preview different image paddings on hover, revert on mouse leave, and commit on click", async () => {
        const { el } = await setupEditor(imageHtml);
        await openImageDropdown("image_padding");
        await expectElementCount(".image_padding_selector", 1);
        await hover(getDropdownItem("Small"));
        expect("img").toHaveClass("p-1");

        await hover(getDropdownItem("Medium"));
        expect("img").toHaveClass("p-2");

        await hover(getDropdownItem("Large"));
        expect("img").toHaveClass("p-3");

        await hover(getDropdownItem("XL"));
        expect("img").toHaveClass("p-5");

        await hover(getDropdownItem("None"));
        expect("img").toHaveClass("p-0");

        await hover(el);
        expect("img").not.toHaveClass("p-2");

        await hover(getDropdownItem("Large"));
        await animationFrame();
        expect("img").toHaveClass("p-3");

        await click(getDropdownItem("Large"));
        await animationFrame();
        expect(".image_padding_selector").toHaveCount(0);
        expect("img").toHaveClass("p-3");
    });

    test.tags("desktop");
    test("should revert preview when mouse leaves without applying image padding (existing padding)", async () => {
        const { el } = await setupEditor(imageP2Html);
        await openImageDropdown("image_padding");
        await expectElementCount(".image_padding_selector", 1);
        await hover(getDropdownItem("Large"));
        expect("img").toHaveClass("p-3");
        await hover(el);
        expect("img").toHaveClass("p-2");
    });
});

describe("Image padding preview with keyboard", () => {
    test.tags("desktop");
    test("should preview different image paddings while navigating with keyboard and revert on Escape", async () => {
        await setupEditor(imageHtml);
        await openImageDropdown("image_padding");
        await expectElementCount(".image_padding_selector", 1);
        await press("ArrowDown");
        expect(getDropdownItem("None")).toBeFocused();

        await press("ArrowDown");
        expect(getDropdownItem("Small")).toBeFocused();
        expect("img").toHaveClass("p-1");

        await press("ArrowDown");
        expect(getDropdownItem("Medium")).toBeFocused();
        expect("img").toHaveClass("p-2");

        await press("Escape");
        await animationFrame();
        expect("img").not.toHaveClass("p-1");
    });

    test.tags("desktop");
    test("should revert preview when Escape closes the dropdown (existing padding)", async () => {
        await setupEditor(imageP2Html);
        await openImageDropdown("image_padding");
        await expectElementCount(".image_padding_selector", 1);
        await press("ArrowDown");
        await press("ArrowDown");

        expect(getDropdownItem("Small")).toBeFocused();
        expect("img").toHaveClass("p-1");
        await press("Escape");
        await animationFrame();
        expect("img").toHaveClass("p-2");
    });
});

describe("Image padding preview with mixed interactions", () => {
    test.tags("desktop");
    test("should update preview when switching from hover to keyboard navigation, and revert on Escape", async () => {
        await setupEditor(imageP2Html);
        await openImageDropdown("image_padding");
        await expectElementCount(".image_padding_selector", 1);
        await hover(getDropdownItem("Large"));

        await press("ArrowDown");

        expect(getDropdownItem("XL")).toBeFocused();
        expect("img").toHaveClass("p-5");
        await press("Escape");
        await animationFrame();
        expect("img").toHaveClass("p-2");
    });
});

describe("Image alignment preview with mouse hover", () => {
    test.tags("desktop");
    test("should preview different image alignments on hover, revert on mouse leave, and commit on click", async () => {
        const { el } = await setupEditor(imageHtml);
        await openImageDropdown("image_align");
        await expectElementCount(".o-we-toolbar-dropdown", 1);

        await hover(queryOne(`.o-dropdown-item[title="Wrap text"]`));
        expect("img").toHaveClass("float-start");

        await hover(queryOne(`.o-dropdown-item[title="Break text"]`));
        expect("img").toHaveClass("d-block");

        await hover(queryOne(`.o-dropdown-item[title="Inline"]`));
        expect("img").not.toHaveClass("float-start");
        expect("img").not.toHaveClass("d-block");

        await hover(el);
        await animationFrame();
        expect(queryOne(`.o-dropdown-item[title="Inline"]`)).toHaveClass("active");
        expect("img").not.toHaveClass("float-start");
        expect("img").not.toHaveClass("d-block");

        await hover(queryOne(`.o-dropdown-item[title="Break text"]`));
        await animationFrame();
        expect("img").toHaveClass("d-block");

        await click(queryOne(`.o-dropdown-item[title="Break text"]`));
        await animationFrame();
        expect(".o-we-toolbar-dropdown").toHaveCount(0);
        expect("img").toHaveClass("d-block");
    });

    test.tags("desktop");
    test("should revert preview when mouse leaves without applying image alignment (existing alignment)", async () => {
        const { el } = await setupEditor(imageFloatHtml);
        await openImageDropdown("image_align");
        await expectElementCount(".o-we-toolbar-dropdown", 1);

        await hover(queryOne(`.o-dropdown-item[title="Break text"]`));
        await animationFrame();
        expect("img").toHaveClass("d-block");

        await hover(el);
        await animationFrame();
        expect(queryOne(`.o-dropdown-item[title="Wrap text"]`)).toHaveClass("active");
        expect("img").toHaveClass("float-start");
        expect("img").not.toHaveClass("d-block");
    });
});

describe("Image alignment preview with keyboard", () => {
    test.tags("desktop");
    test("should preview different image alignments while navigating with keyboard and revert on Escape", async () => {
        await setupEditor(imageHtml);
        await openImageDropdown("image_align");
        await expectElementCount(".o-we-toolbar-dropdown", 1);

        await press("ArrowDown");
        expect(queryOne(`.o-dropdown-item[title="Inline"]`)).toBeFocused();

        await press("ArrowDown");
        expect(queryOne(`.o-dropdown-item[title="Wrap text"]`)).toBeFocused();
        expect("img").toHaveClass("float-start");

        await press("ArrowDown");
        expect(queryOne(`.o-dropdown-item[title="Break text"]`)).toBeFocused();
        expect("img").toHaveClass("d-block");

        await press("Escape");
        await animationFrame();
        expect("img").not.toHaveClass("float-start");
        expect("img").not.toHaveClass("d-block");
    });

    test.tags("desktop");
    test("should revert preview when Escape closes the dropdown (existing alignment)", async () => {
        await setupEditor(imageFloatHtml);
        await openImageDropdown("image_align");
        await expectElementCount(".o-we-toolbar-dropdown", 1);

        await press("ArrowDown");
        await press("ArrowDown");
        expect("img").toHaveClass("float-start");

        await press("Escape");
        await animationFrame();
        expect("img").toHaveClass("float-start");
        expect("img").not.toHaveClass("d-block");
    });
});

describe("Image alignment preview with mixed interactions", () => {
    test.tags("desktop");
    test("should update preview when switching from hover to keyboard navigation, and revert on Escape", async () => {
        await setupEditor(imageFloatHtml);
        await openImageDropdown("image_align");
        await expectElementCount(".o-we-toolbar-dropdown", 1);

        await hover(queryOne(`.o-dropdown-item[title="Break text"]`));
        expect("img").toHaveClass("d-block");

        await press("ArrowDown");
        expect(queryOne(`.o-dropdown-item[title="Inline"]`)).toBeFocused();
        expect("img").not.toHaveClass("float-start");
        expect("img").not.toHaveClass("d-block");

        await press("Escape");
        await animationFrame();
        expect("img").toHaveClass("float-start");
        expect("img").not.toHaveClass("d-block");
    });
});
